//
// Created by lychee on 25-3-12.
//
#include "thread_queue.h"
#include "client_shutdown.h"
#include "periodic_worker.h"
#include "stop_wait.h"
#include "../../sys/maintenance_control.h"
//#include "../sublibrary2/include/sublib2/sublib2.h"
#ifndef BDW_CLE_HTTP_STRU_H

//#include "http_stru.h"

#endif

#include "re2match.h"
#include "command_input.hpp"
#include "file_check.h"
#include "cbpf.h"
//#include "sublib2/sublib2.h"
#include "alert_report.h"
#include <csignal>
#include <stdexcept>
#include <memory>
#include "owner.h"
#include <iostream>
#include <chrono>
#include "net_detect.h"
#include "pool.h"
#include "run_only_one.h"
#include "become_daemon.h"
#include "spdlogheader.h"
//#include "config.h"
#include "inotify_watch.h"
#include "check_process_status.h"
#include "confid.h"

static const std::string client_config_path = "client-config.json";

void terminate_handler2() {


//    initialize_logger(logger)
    if (std::exception_ptr eptr = std::current_exception()) {
        try {
            std::rethrow_exception(eptr);
        } catch (const std::exception &e) {
            logger_daily_console->critical("bdw_client 未处理的异常导致程序终止: {}", e.what());
        }
    } else {

        logger_daily_console->critical("bdw_client 未处理的异常导致程序终止: unknown exception");
    }
    std::filesystem::path pid_file("/var/run/bdw_client.pid");
    if (std::filesystem::exists(pid_file)) {
        std::filesystem::remove(pid_file);

    }
    logger_daily_console->warn("delete /var/run/bdw_client.pid terminate_handler");
    logger_daily_console->flush();

    abort();
}

void error_signal_handler(int signal) {

    logger_daily_console->critical("bdw_client 收到信号: {} .exit", signal);
    std::filesystem::path pid_file("/var/run/bdw_client.pid");
    if (std::filesystem::exists(pid_file)) {
        std::filesystem::remove(pid_file);
        logger_daily_console->warn("delete /var/run/bdw_client.pid {} error_signal_handler", signal);

    }
    logger_daily_console->flush();

    exit(signal);
}

namespace {

// Separate eventfds keep a reload from consuming the process-wide stop signal.
class CollectorSignal {
    int fd_ = ::eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);

public:
    CollectorSignal() = default;
    CollectorSignal(const CollectorSignal&) = delete;
    CollectorSignal& operator=(const CollectorSignal&) = delete;
    ~CollectorSignal() { if (fd_ >= 0) ::close(fd_); }

    int fd() const noexcept { return fd_; }

    void notify() const noexcept {
        const std::uint64_t value = 1;
        while (::write(fd_, &value, sizeof(value)) < 0 && errno == EINTR) {}
    }
};

constexpr std::size_t capture_slots = 5;

class CaptureGroup {
    CollectorSignal stop_;
    std::unique_ptr<lc::ThreadPool> pool_ = std::make_unique<lc::ThreadPool>(capture_slots);
    net_hs_scanner::PacketFilter& filter_;

public:
    const net_hs_scanner::Interfaces interfaces;
    const bool lookup_enabled;
    const unsigned outbound_idle_sec;

    CaptureGroup(net_hs_scanner::Interfaces names, const re2match::Snapshot& settings,
                 net_hs_scanner::PacketFilter& filter)
        : filter_(filter), interfaces(std::move(names)), lookup_enabled(settings.netstat_bash_on),
          outbound_idle_sec(settings.outbound_idle_sec) {
        if (stop_.fd() < 0) throw std::runtime_error("Cannot create capture stop notification");
    }

    void start(threadsafe_queue<bdw_http::SocketTuple>& packets,
               bdw_runtime::CollectorStartup *startup) {
        const auto generation = filter_.begin_capture(interfaces, lookup_enabled);
        for (const auto& entry : interfaces) {
            pool_->enqueue([name = entry.second, fd = stop_.fd(), generation, &packets,
                            idle_sec = outbound_idle_sec,
                            check = bdw_runtime::CollectorStartup::require(startup)] {
                if (bdw_runtime::wait_for_stop(fd, 0)) return;
                cbpf_collect collector(name, check.get());
                collector.listeh_cbpf_until_stopped(packets, fd, generation, idle_sec);
            });
        }
    }

    ~CaptureGroup() {
        stop_.notify();
        filter_.suspend_capture();
        pool_.reset();  // Join receivers before releasing this generation's owner resources.
        filter_.end_capture();
    }
};

void apply_capture_settings(const re2match::Snapshot& settings,
                            threadsafe_queue<bdw_http::SocketTuple>& packets,
                            std::unique_ptr<CaptureGroup>& captures,
                            net_hs_scanner::PacketFilter& filter,
                            bdw_runtime::CollectorStartup *startup = nullptr) {
    net_hs_scanner::Interfaces available;
    if (settings.bpf_on) {
        for (const auto &name : settings.if_name) {
            if (!bdw_config::specified_interface(name)) continue;
            if (const auto index = ::if_nametoindex(name.c_str()))
                available.emplace(index, name);
        }
    }
    if (startup && settings.bpf_on && (available.empty() ||
        available.size() != settings.if_name.size() || available.size() > capture_slots)) {
        throw std::runtime_error("Cannot initialize all configured capture interfaces");
    }
    if (captures && captures->interfaces == available &&
        captures->lookup_enabled == settings.netstat_bash_on &&
        captures->outbound_idle_sec == settings.outbound_idle_sec) return;

    captures.reset();
    if (available.empty()) return;
    auto next = std::make_unique<CaptureGroup>(std::move(available), settings, filter);
    next->start(packets, startup);
    captures = std::move(next);
}

} // namespace

static int run_collectors(confid_::ConfigManager& confid, std::string& config_path,
                          AlertReportHttp& client, bdw_runtime::StopNotification& stop,
                          const bdw_runtime::MaintenanceControl& control,
                          std::set<std::string>& seen, bool& paused) {
    using namespace bdw_runtime;
    threadsafe_queue<bdw_http::SocketTuple> packets("SocketTuple", 20480);
    threadsafe_queue<bdw_http::AlertReport> alerts("AlertReport", 20000);
    // A fresh collection cycle can stop without consuming the process-wide TERM.
    std::unique_ptr<CollectorSignal> cycle;
    if (control.enabled()) cycle = std::make_unique<CollectorSignal>();
    const int fd = cycle ? cycle->fd() : stop.fd();
    if (fd < 0) return EXIT_FAILURE;
    std::thread sender, detector, watcher, history, files, rules, process_check;
    CollectorSignal reload;
    if (reload.fd() < 0) {
        logger_daily_console->error("Failed to set up watcher reload notification");
        return EXIT_FAILURE;
    }
    net_hs_scanner::PacketFilter filter(bdw::owner::lookup, bdw::owner::stop, ::if_nametoindex,
                                        net_hs_scanner::legacy_lookup, bdw::owner::lookup_syn);
    std::unique_ptr<CollectorStartup> startup;
    std::unique_ptr<CaptureGroup> captures;
    int status = EXIT_SUCCESS;
    bool cancelled = false;
    try {
        sender = std::thread(&AlertReportHttp::processAlertFromQueue, &client, std::ref(alerts));
        detector = std::thread(net_hs_scanner::detect_sock_tuple_live, std::ref(packets),
                               std::ref(alerts), std::ref(filter));
        if (cycle) startup = std::make_unique<CollectorStartup>();
        const auto initial = re2match::instance().snapshot();
        apply_capture_settings(*initial, packets, captures, filter, startup.get());
        watcher = std::thread([&seen, &alerts, fd, &reload,
                               check = CollectorStartup::require(initial->file_watch_list.empty()
                                                                ? nullptr : startup.get())] {
            inotify_watch::watch_events([] { return re2match::instance().snapshot(); },
                                        seen, alerts, fd, reload.fd(), check.get());
        });
        if (startup && !startup->wait(control, stop.fd(), cancelled))
            throw std::runtime_error("Collector initialization incomplete");
        history = bdw_commands::start(alerts,fd);
        const int frequency = re2match::instance().snapshot()->file_ioc_freq;
        file_ioc_detect::file_ioc_logger->flush_on(spdlog::level::info);
        file_ioc_detect::file_ioc_logger->info("file_ioc_compare_timer start timmer file ioc detection");
        file_ioc_detect::file_ioc_logger->info(" file_ioc_compare_timer set file check freq: {}", frequency);
        files = std::thread([fd, frequency, &alerts] {
            run_periodic(fd, 1, 1, frequency, [&alerts] {
                union sigval context{};
                context.sival_ptr = &alerts;
                file_ioc_detect::doFileDetectionTimer(context);
            }, *file_ioc_detect::file_ioc_logger);
        });
        rules = std::thread([fd, &reload, &captures, &packets, &filter] {
            run_periodic(fd, 20, 0, 300, [&] {
                auto& rules = re2match::instance();
                if (!rules.reload_rules(client_config_path)) {
                    logger_daily_console->warn("Rule reload failed, retaining previous rules");
                    return;
                }
                if (wait_for_stop(fd, 0)) return;
                reload.notify();
                apply_capture_settings(*rules.snapshot(), packets, captures, filter);
            }, *logger_daily_console);
        });
        if (!control.enabled() && confid.deploy_mode_ == "nohup" && !wait_for_stop(fd, 0)) {
            do_daemon_check_init(config_path, logger_daily_console);
            process_check = std::thread([fd, &config_path] {
                run_periodic(fd, 300, 0, 600, [&config_path] {
                    union sigval context{};
                    context.sival_ptr = &config_path;
                    do_daemon_check(context);
                }, *logger_daily_console);
            });
        }
        if (!cycle) {
            wait_for_stop(fd, -1);
        } else if (!wait_for_stop(stop.fd(), 0)) {
            if (!control.ready("bdw_client")) {
                status = EXIT_FAILURE;
            } else {
                const auto event = control.wait(stop.fd());
                paused = event == ControlEvent::Pause;
                if (!paused && event != ControlEvent::Stop) status = EXIT_FAILURE;
            }
        }
    } catch (...) {
        if (!cancelled) status = EXIT_FAILURE;
    }

    // Capture workers may still be publishing packets. The detector in turn
    // may publish alerts, so keep the downstream consumer alive until last.
    if (cycle) cycle->notify();
    else stop.request();
    // The reload worker is the sole owner of capture changes after startup.
    if (rules.joinable()) rules.join();
    captures.reset();
    if (paused && !control.send("PAUSED")) status = EXIT_FAILURE;
    packets.close();
    if (detector.joinable()) detector.join();
    if (watcher.joinable()) watcher.join();
    if (history.joinable()) history.join();
    if (files.joinable()) files.join();
    if (process_check.joinable()) process_check.join();
    alerts.close();
    if (sender.joinable()) sender.join();

    const auto p = packets.counters();
    const auto a = alerts.counters();
    logger_daily_console->info("Collector stopped. Packets accepted={} popped={} alerts accepted={} "
                               "popped={} full={} closed={}",
                               p.accepted, p.popped, a.accepted, a.popped, a.rejected_full,
                               a.rejected_closed);
    if (paused && (p.accepted != p.popped || a.accepted != a.popped))
        status = EXIT_FAILURE;
    if (status != EXIT_SUCCESS) logger_daily_console->error("Collector startup or control failed");
    logger_daily_console->flush();
    return status;
}

#include "../../config/program_version.h"
#include "../../sys/collector_loggers.h"

int main(int argc, char* argv[]) {
    if (bdw_version::print_if_requested(argc, argv, "bdw_client")) return 0;
    if (argc==2 && std::string_view(argv[1])=="--probe-command-source") {
        bdw_commands::Handle probe(bdw_exec_open(1),bdw_exec_close);
        std::cout << (probe ? "ebpf" : "history") << std::endl;
        return std::cout.good()?0:1;
    }
    // Normal startup still opens relative logs before daemonization or chdir.
    bdw_runtime::MaintenanceControl control;
    if (!control.valid() || (control.enabled() && (argc != 2 || control.start_paused())))
        return EXIT_FAILURE;
    command_history::command_watch_logger.get();
    file_ioc_detect::file_ioc_logger.get();
    net_hs_scanner::net_scan_logger.get();
    logger_daily_console.get();
    inotify_watch::inotify_watch_logger.get();
    cbpf_collect_logger.get();
    alert_report_logger.get();
    if (argc == 3) {
        if (std::string(argv[2]) == "daemon") becomeDaemon(0);
    } else if (argc != 2) {
        std::cerr << "error argv" << std::endl;
        return 0;
    }
    bdw_runtime::StopNotification stop;
    if (!stop.install()) {
        logger_daily_console->error("Failed to set up client stop notification");
        return EXIT_FAILURE;
    }
    constexpr auto pid_file = "/var/run/bdw_client.pid";
    bdw_runtime::ClientPid pid(createPidFile("bdw_client", pid_file, 1), pid_file);
    std::string config_path = argv[1];
    if (!std::filesystem::is_directory(config_path) || ::chdir(config_path.c_str()) != 0) {
        std::cerr << "Invalid client working directory" << std::endl;
        return 0;
    }
    logger_daily_console->info("bdw_client start exec under: {}", std::filesystem::current_path().string());
    std::set_terminate(terminate_handler2);
    std::signal(SIGSEGV, error_signal_handler);
    std::signal(SIGABRT, error_signal_handler);
    std::signal(SIGFPE, error_signal_handler);
    std::signal(SIGILL, error_signal_handler);
    std::signal(SIGPIPE, error_signal_handler);

    std::error_code ec;
    if (!std::filesystem::is_regular_file(client_config_path, ec) ||
        !re2match::instance().reload_rules(client_config_path)) {
        logger_daily_console->error("Initial rule load failed");
        return EXIT_FAILURE;
    }
    confid_::ConfigManager confid(client_config_path);
    confid.working_directory = config_path;
    if (!std::filesystem::is_directory(confid.working_directory)) {
        std::cerr << "error working_directory_dir" << std::endl;
        return 0;
    }
    if (bdw_runtime::wait_for_stop(stop.fd(), 0)) return EXIT_SUCCESS;
    AlertReportHttp client(confid.getServerAddr(), confid.getServerAddrSsl(), confid.getAgentGuid(),
                           confid.getClientVersion(), confid.getLicenseGuid(), confid.getDeviceCategory(),
                           confid.getIfName(), confid.getSslOn(), confid.getSslKey());
    client.agentInfoReport();
    if (bdw_runtime::wait_for_stop(stop.fd(), 0)) return EXIT_SUCCESS;
    std::set<std::string> seen;
    while (!bdw_runtime::wait_for_stop(stop.fd(), 0)) {
        bool paused = false;
        const auto result = run_collectors(confid, config_path, client, stop, control, seen, paused);
        if (result != EXIT_SUCCESS || !paused) return result;
        if (bdw_runtime::wait_for_stop(stop.fd(), 0)) break;
        if (!control.send("DRAINED")) return EXIT_FAILURE;
        const auto event = control.wait(stop.fd());
        if (event == bdw_runtime::ControlEvent::Stop) break;
        if (event != bdw_runtime::ControlEvent::Resume) return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
