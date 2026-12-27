#include "alert_enqueue.h"
#include "inotify_watch.h"
#include "spdlog/sinks/ostream_sink.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <memory>
#include <sys/eventfd.h>
#include <sstream>
#include <thread>
#include <vector>

namespace {
using Alert = bdw_http::AlertReport;
using Queue = threadsafe_queue<Alert>;
using Publisher = bdw_queue::AlertEnqueuer;

// The production watcher owns the set on a single thread.
bool watcher_rejection(spdlog::logger& logger) {
    Queue queue("file", 1);
    Publisher publisher("RealTimeFileWatching");
    std::set<std::string> seen;
    for (int i = 0; i < 2000; ++i) seen.insert(std::to_string(i));
    const auto before = seen;
    std::string folder = "/fixture";
    const std::unordered_set<std::string> extensions{".bin"};
    alignas(inotify_event) unsigned char storage[sizeof(inotify_event) + 64]{};
    auto* event = reinterpret_cast<inotify_event*>(storage);
    event->mask = IN_CREATE;
    event->len = 64;
    constexpr char name[] = "sample.bin";
    std::memcpy(event->name, name, sizeof(name));
    auto observe = [&](std::int64_t time) {
        return inotify_watch::submit_inotify_alert(event, folder, extensions, seen,
                                                  queue, publisher, logger, time);
    };
    Alert first{};
    first.uuid = "original";
    if (!queue.push(first) || observe(300000) || seen != before ||
        publisher.rejected_full() != 1 || queue.size() != 1) return false;
    Alert pulled{};
    if (!queue.try_pop(pulled) || pulled.uuid != first.uuid) return false;
    if (!observe(300001) || seen.size() != 1 || observe(599999) ||
        publisher.rejected_full() != 1 || !queue.try_pop(pulled) ||
        pulled.file_name != name || pulled.folder_path != folder ||
        pulled.detection_source != bdw_http::DetectionSource::RealTimeFileWatching)
        return false;
    if (!observe(600000) || seen.size() != 2 || !queue.try_pop(pulled)) return false;
    event->mask = IN_MODIFY;
    if (!observe(600001) || seen.size() != 3) return false;
    queue.close();
    const auto saved = seen;
    event->mask = IN_DELETE;
    if (observe(600002) || saved != seen || publisher.rejected_closed() != 1 ||
        !queue.wait_and_pop() || queue.wait_and_pop()) return false;
    const auto stats = queue.counters();
    return stats.accepted == 4 && stats.popped == 4 && stats.rejected_full == 1 &&
           stats.rejected_closed == 1;
}

bool watcher_arrival(spdlog::logger& logger) {
    Queue queue("file", 1);
    Publisher publisher("RealTimeFileWatching");
    std::set<std::string> seen;
    std::string folder = "/fixture";
    const std::unordered_set<std::string> extensions{"txt"};
    alignas(inotify_event) unsigned char storage[sizeof(inotify_event) + 64]{};
    auto* event = reinterpret_cast<inotify_event*>(storage);
    event->len = 64;
    auto observe = [&](std::uint32_t mask, const char* name, std::int64_t time) {
        event->mask = mask;
        ++event->cookie;
        std::memcpy(event->name, name, std::strlen(name) + 1);
        return inotify_watch::submit_inotify_alert(event, folder, extensions, seen,
                                                  queue, publisher, logger, time);
    };
    Alert a{};
    if (observe(IN_MOVED_TO, "a.tmp", 300000) || !seen.empty()) return false;
    if (!queue.push(a) || observe(IN_MOVED_TO, "a.txt", 300001) || !seen.empty() ||
        publisher.rejected_full() != 1 || !queue.try_pop(a)) return false;
    if (!observe(IN_MOVED_TO, "a.txt", 300002) || !queue.try_pop(a) ||
        a.file_event != "CREATE |" || a.file_name != "a.txt" ||
        a.folder_path != folder || event->mask != IN_MOVED_TO) return false;
    if (observe(IN_MOVED_TO, "a.txt", 300003) || observe(IN_CREATE, "a.txt", 599999)) return false;
    if (!observe(IN_CREATE, "b.txt", 300004) || !queue.try_pop(a) ||
        observe(IN_MOVED_TO, "b.txt", 300005)) return false;
    if (!observe(IN_MOVED_TO | IN_ISDIR, "a.txt", 300006) ||
        !queue.try_pop(a) || a.file_event != "ISDIR |CREATE |") return false;
    if (!observe(IN_MODIFY, "a.txt", 300007) || !queue.try_pop(a) ||
        a.file_event != "MODIFY |") return false;
    folder = "/other";
    if (!observe(IN_MOVED_TO, "a.txt", 300008) || !queue.try_pop(a) ||
        a.folder_path != folder) return false;
    folder = "/fixture";
    return observe(IN_MOVED_TO, "a.txt", 600000) && queue.try_pop(a) &&
           a.file_event == "CREATE |" && seen.size() == 6;
}

// The real watcher waits on both notifications even when it has no directories.
bool watcher_reload(const std::string& folder) {
    using namespace std::chrono_literals;
    struct Settings {
        std::unordered_set<std::string> file_watch_list;
        std::unordered_set<std::string> file_check_extension;
        int revision = 0;
    };
    std::shared_ptr<const Settings> current = std::make_shared<Settings>();
    std::atomic<int> observed{-1};
    Queue queue("file", 8);
    std::set<std::string> seen;
    const int stop = ::eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
    const int reload = ::eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
    if (stop < 0 || reload < 0) {
        if (stop >= 0) ::close(stop);
        if (reload >= 0) ::close(reload);
        return false;
    }

    auto notify = [](int fd) {
        const std::uint64_t value = 1;
        return ::write(fd, &value, sizeof(value)) == sizeof(value);
    };
    auto wait_until = [](auto ready) {
        const auto deadline = std::chrono::steady_clock::now() + 1s;
        while (!ready()) {
            if (std::chrono::steady_clock::now() >= deadline) return false;
            std::this_thread::sleep_for(1ms);
        }
        return true;
    };
    auto snapshot = [&] {
        auto settings = std::atomic_load(&current);
        observed.store(settings->revision);
        return settings;
    };
    std::thread watcher([&] { inotify_watch::watch_events(snapshot, seen, queue, stop, reload); });

    int revision = 0;
    auto apply = [&](bool enabled, const std::string& extension) {
        // A second read fences the first reconciliation on the watcher thread.
        for (int i = 0; i < 2; ++i) {
            auto next = std::make_shared<Settings>();
            if (enabled) next->file_watch_list.insert(folder);
            next->file_check_extension.insert(extension);
            next->revision = ++revision;
            std::atomic_store(&current, std::shared_ptr<const Settings>(next));
            if (!notify(reload) || !wait_until([&] { return observed.load() == revision; })) return false;
        }
        return true;
    };
    auto create = [&](const std::string& name) {
        const int fd = ::open((folder + "/" + name).c_str(), O_CREAT | O_EXCL | O_WRONLY, 0600);
        return fd >= 0 && ::close(fd) == 0;
    };
    constexpr auto bucket_ms = 5 * 60 * 1000;
    const auto before = common_func::now() / bucket_ms;
    const bool applied = wait_until([&] { return observed.load() == 0; }) &&
                         apply(true, ".one") && create("repeat.one") &&
                         wait_until([&] { return queue.size() == 1; }) &&
                         apply(false, ".one") && ::unlink((folder + "/repeat.one").c_str()) == 0 &&
                         create("disabled.one") && apply(true, ".one") && create("repeat.one") &&
                         create("barrier.one") && wait_until([&] { return queue.size() >= 2; }) &&
                         apply(true, ".two") && create("excluded.one") && create("last.two") &&
                         wait_until([&] { return queue.size() >= 3; });
    const bool notified = notify(stop);
    watcher.join();
    ::close(reload);
    ::close(stop);
    queue.close();
    if (!applied || !notified) return false;

    auto first = queue.wait_and_pop();
    auto barrier = queue.wait_and_pop();
    if (!first || !barrier || first->folder_path != folder || first->file_name != "repeat.one") return false;
    // A wall-clock boundary may legitimately admit one more creation.
    if (before != common_func::now() / bucket_ms && barrier->file_name == "repeat.one") {
        barrier = queue.wait_and_pop();
    }
    auto last = queue.wait_and_pop();
    return barrier && barrier->file_name == "barrier.one" && last && last->folder_path == folder && last->file_name == "last.two" &&
           !queue.wait_and_pop() && seen.size() == queue.counters().popped;
}

bool rejection_accounting() {
    std::ostringstream log;
    auto sink = std::make_shared<spdlog::sinks::ostream_sink_mt>(log);
    spdlog::logger logger("checks", sink);
    logger.set_pattern("%v");
    Queue queue("alerts", 1);
    Alert a{};
    a.process_name = "private-marker";
    a.file_name = "private-file";
    if (queue.push_with_result(a) != Queue::PushResult::accepted) return false;
    Publisher network("RealTimeNetwork");
    Publisher commands("RealTimeCommand");
    Publisher periodic("ScheduleFileCheck");
    std::vector<std::thread> writers;
    for (int i=0; i<4; ++i) {
        writers.emplace_back([&] {
            for (int n=0; n<8; ++n) network.submit(queue, a, logger);
        });
    }
    for (auto& writer : writers) writer.join();
    if (commands.submit(queue, a, logger) || periodic.submit(queue, a, logger)) return false;
    queue.close();
    if (commands.submit(queue, a, logger) || periodic.submit(queue, a, logger) ||
        network.submit(queue, a, logger)) return false;
    const auto stats = queue.counters();
    const auto messages = log.str();
    return stats.rejected_full == 34 && stats.rejected_closed == 3 &&
           network.rejected_full() == 32 && commands.rejected_full() == 1 &&
           periodic.rejected_full() == 1 && commands.rejected_closed() == 1 &&
           network.rejected_closed() == 1 && periodic.rejected_closed() == 1 &&
           messages.find("private-") == std::string::npos &&
           messages.find("source=RealTimeNetwork reason=full count=32") != std::string::npos &&
           messages.find("source=RealTimeCommand reason=closed count=1") != std::string::npos &&
           std::count(messages.begin(), messages.end(), '\n') == 11 &&
           queue.wait_and_pop() && !queue.wait_and_pop();
}
} // namespace

int main() {
    std::ostringstream log;
    auto sink = std::make_shared<spdlog::sinks::ostream_sink_mt>(log);
    spdlog::logger logger("watcher", sink);
    if (!watcher_rejection(logger)) return 1;
    if (!watcher_arrival(logger)) return 5;
    if (!rejection_accounting()) return 2;
    std::string folder = "./watch-XXXXXX";
    if (!::mkdtemp(folder.data())) return 3;
    const bool switched = watcher_reload(folder);
    std::error_code error;
    std::filesystem::remove_all(folder, error);
    if (!switched || error) return 4;
    return 0;
}
