#include "client_shutdown.h"
#include "periodic_worker.h"

#include <chrono>
#include <fcntl.h>
#include <future>
#include <thread>
#include <vector>
#include "spdlog/sinks/null_sink.h"

using namespace bdw_runtime;
using namespace std::chrono_literals;

namespace {
bool waiters() {
    StopNotification stop;
    if (!stop.install() || wait_for_stop(stop.fd(), 0)) return false;
    int pipe_fds[2];
    if (::pipe(pipe_fds) != 0) return false;
    std::vector<std::future<bool>> readers;
    for (int i = 0; i < 3; ++i) {
        readers.emplace_back(std::async(std::launch::async, [&] {
            return !wait_readable(pipe_fds[0], stop.fd());
        }));
    }
    auto missing_file = std::async(std::launch::async, [&] {
        return wait_for_stop(stop.fd(), 20000);
    });
    std::raise(SIGTERM);
    for (auto& reader : readers) if (!reader.get()) return false;
    if (!missing_file.get() || !wait_for_stop(stop.fd(), 0)) return false;
    if (::write(pipe_fds[1], "x", 1) != 1) return false;
    // A new waiter sees both descriptors ready. Stop must take priority.
    bool okay = !wait_readable(pipe_fds[0], stop.fd()) && wait_readable(pipe_fds[0], -1);
    ::close(pipe_fds[0]);
    ::close(pipe_fds[1]);
    return okay;
}

bool timer(spdlog::logger& logger) {
    StopNotification stop;
    if (!stop.install()) return false;
    int calls = 0;
    run_periodic(stop.fd(), 0, 1000000, 0, [&] { ++calls; }, logger);
    if (calls != 1) return false;
    std::promise<void> active, finish;
    auto release = finish.get_future();
    std::thread worker([&] {
        run_periodic(stop.fd(), 0, 1000000, 1, [&] {
            active.set_value();
            release.wait();
            ++calls;
        }, logger);
    });
    auto started = active.get_future().wait_for(3s) == std::future_status::ready;
    std::raise(SIGINT);
    finish.set_value();
    worker.join();
    run_periodic(stop.fd(), 0, 1, 0, [&] { ++calls; }, logger);
    return started && calls == 2 && wait_for_stop(stop.fd(), 0);
}

bool pid_ownership() {
    constexpr const char* name = "owner.pid";
    int fd = ::open(name, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return false;
    { ClientPid owner(fd, name); }
    if (::access(name, F_OK) == 0) return false;
    fd = ::open(name, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return false;
    {
        ClientPid owner(fd, name);
        if (::unlink(name) != 0) return false;
        int replacement = ::open(name, O_WRONLY | O_CREAT | O_EXCL, 0600);
        if (replacement < 0) return false;
        ::close(replacement);
    }
    return ::unlink(name) == 0;
}
} // namespace

int main() {
    auto sink = std::make_shared<spdlog::sinks::null_sink_mt>();
    spdlog::logger logger("timer", sink);
    if (!waiters()) return 1;
    if (!timer(logger)) return 2;
    if (!pid_ownership()) return 3;
    return 0;
}
