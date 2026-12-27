//
// Created by lychee on 25-3-19.
//
//
// Created by lychee on 24-6-11.
//
#include <filesystem>
#include <chrono>
#include <optional>
#include <thread>

// Per-request cancellation must not terminate the scheduler on a closed HTTP socket.
#include <sys/socket.h>
#define CPPHTTPLIB_SEND_FLAGS MSG_NOSIGNAL
#include "http_stru.h"
#include "folder.h"
//#include "config.h"
#include "confid.h"

#include "schedule_task_http.h"
#include "investigation_workers.h"
#include "periodic_reports.h"
#include "run_only_one.h"
#include "become_daemon.h"
#include "check_process_status.h"
#include "schedule_task_emitter.h"
#include "schedule_callback_gate.h"
#include "schedule_exit.h"
#include "schedule_shutdown.h"
#include "sch_logger.h"
//#include "schedule_check/task_exec.h"

void terminate_handler() {

//    initialize_logger(logger)
    if (std::exception_ptr eptr = std::current_exception()) {
        try {
            std::rethrow_exception(eptr);
        } catch (const std::exception &e) {
            sch_logger->critical("bdw_sch 未处理的异常导致程序终止: {}", e.what());
        }
    } else {

        sch_logger->critical("bdw_sch 未处理的异常导致程序终止: unknown exception");
    }
//    std::filesystem::path pid_file("/var/run/bdw_sch.pid");
//    if (std::filesystem::exists(pid_file)) {
//        std::filesystem::remove(pid_file);
//        logger->warn("delete /var/run/bdw_sch.pid terminate_handler");
//
//    }
    sch_logger->flush();

    abort();
}

void error_signal_handler(int signal) {
    sch_logger->critical("bdw_sch 收到信号: {} .exit", signal);

//
//    std::filesystem::path pid_file("/var/run/bdw_sch.pid");
//    if (std::filesystem::exists(pid_file)) {
//        std::filesystem::remove(pid_file);
//        logger->warn("delete /var/run/bdw_sch.pid {} error_signal_handler", signal);
//
//    }
    sch_logger->flush();
    sch_logger->warn("Exiting now...");
    sch_logger->flush();
    exit(0);
}

namespace {

struct ScheduleTimers {
    PeriodicTimers periodic{addAgentScheduleQueue};
    std::optional<timer_t> daemon;

    ~ScheduleTimers() { stop(); }

    int finish() {
        stop();
        return scheduleExit().result();
    }

    void stop() {
        // timer_delete alone cannot prevent a queued SIGEV_THREAD callback from starting.
        scheduleCallbackGate().close();
        periodic.stop();
        if (daemon) {
            timer_delete(*daemon);
            daemon.reset();
        }
    }
};

} // namespace

#include "../../config/program_version.h"

#include "schedule_maintenance.h"

int main(int argc, char *argv[]) {
    if (bdw_version::print_if_requested(argc, argv, "bdw_sch")) return 0;
    // Normal startup still opens relative logs before daemonization or chdir.
    bdw_runtime::MaintenanceControl control;
    if (!control.valid() || (control.enabled() && argc != 2)) return EXIT_FAILURE;
    sch_logger.get();
    logger_daily_console.get();

// test update
//
    if (argc == 3) {
        std::string daemon = argv[2];
        if (daemon == "daemon") {
            becomeDaemon(0);
        }
    } else if (argc != 2) {
        std::cerr << "error argv" << std::endl;
        return 0;
    }
    auto &exitState = scheduleExit();
    auto &stop = exitState.stop;
    if (!exitState.install()) {
        sch_logger->error("Failed to set up scheduler stop notification");
        return EXIT_FAILURE;
    }
    const auto stopping = [&stop] { return bdw_runtime::wait_for_stop(stop.fd(), 0); };

    sch_logger->info(" bdw sch start");
    sch_logger->flush();

    constexpr auto pid_file = "/var/run/bdw_sch.pid";
    bdw_runtime::ClientPid pid(createPidFile("bdw_sch", pid_file, 1), pid_file);
    if (stopping()) return EXIT_SUCCESS;
    std::string config_path = argv[1];
//    std::string config_path = ".";

    auto config_path_dir = std::filesystem::directory_entry(config_path);
    if (!config_path_dir.exists() || !config_path_dir.is_directory()) {
        std::cerr << "error config_path_dir " << config_path << std::endl;
        return 0;
    }
    std::filesystem::path currentPath = std::filesystem::current_path();

    if (chdir(std::filesystem::absolute(config_path_dir.path()).c_str()) != 0) {
        std::cerr << "error chdir " << config_path << std::endl;
        sch_logger->info(" bdw_sch error chdir under: {}", std::filesystem::absolute(currentPath).string());

        return 0;
    }

    sch_logger->info(" bdw_sch start exec under: {}", std::filesystem::absolute(currentPath).string());


    sch_logger->flush_on(spdlog::level::warn);


    std::set_terminate(terminate_handler);
    std::signal(SIGSEGV, error_signal_handler);
    std::signal(SIGABRT, error_signal_handler);
    std::signal(SIGFPE, error_signal_handler);
    std::signal(SIGILL, error_signal_handler);

    if (stopping()) return EXIT_SUCCESS;

//    config_::ConfigForBDW config_all("client-grpc-config.json", "config-rules.json");
//    config_all.load_client_config();

//    config_all.load_client_rules_config();
    std::string client_config_path = "client-config.json";
    if(not std::filesystem::directory_entry(client_config_path).is_regular_file()){
        logger_daily_console->error("sch_logger cannot find  config exit...");
        sch_logger->error("cannot find  config exit...");

        exit(0);
    }
    confid_::ConfigManager confid(client_config_path);
    confid.working_directory = config_path;
//    return 0;
//    config_all._schedule_config.init(config_all.get_client_rules_config_path());


//    std::string pid_file{"/var/run/bdw_daemon.pid"};
//    std::string prog_name = "bdw_daemon";
//    createPidFile(prog_name.c_str(), pid_file.c_str(), 1);


//    std::ifstream cert_file("cert.pem");
//
//    std::string server_cert;
//    server_cert.assign((std::istreambuf_iterator<char>(cert_file)), std::istreambuf_iterator<char>());
//
//    grpc::SslCredentialsOptions ssl_opts;
//    ssl_opts.pem_root_certs = server_cert;

    // // options.pem_cert_chain
//    auto channel_creds = grpc::SslCredentials(ssl_opts);
//    http_folder::system_info_query task_exec(config_all.get_client_rules_config_path());
//    grpc::ChannelArguments g_args;
//    http_folder::system_info_query task_exec(confid.getCommandLineConfig().net_ls,
//                                             confid.getCommandLineConfig().schedule_task_ls,
//                                             confid.getCommandLineConfig().process_detail,
//                                             confid.getCommandLineConfig().process_ls,
//                                             confid.getCommandLineConfig().service_ls,
//                                             confid.getCommandLineConfig().service_detail);

//    g_args.SetMaxReceiveMessageSize(1024 * 1024 * 100);
//    g_args.SetMaxSendMessageSize(1024 * 1024 * 100);

//    invest::AgentInvestClient client(
//            grpc::CreateCustomChannel(config_all._client_grpc_config.server_addr, channel_creds, g_args),
//            config_all._client_grpc_config.agent_guid,
//            config_all._client_grpc_config.server_addr,
//            config_all._client_grpc_config.invest_addr,
//            config_all._client_grpc_config.rc_d,
//            config_all._client_grpc_config.sys_module);
//
//    ScheduleTaskGrpc client(
//            grpc::CreateCustomChannel(config_all._client_grpc_config.server_addr, channel_creds, g_args),
//            config_all._client_grpc_config, task_exec, config_all._file_rules_config.file_check_path);
    ScheduleTashHttp client(
            client_config_path
            );

    /* Normally a daemon would live forever; we just sleep for a while */
    sch_logger->info(" starting register or start");

//    return 0;f
//schedule task
    if (stopping()) return EXIT_SUCCESS;
    const auto res = client.agentOnBoardOrOnline();
    if (stopping()) return EXIT_SUCCESS;

    ScheduleTimers timers;
    auto applyTimers = [&] {
        const auto &intervals = client.taskIntervals();
        const auto failed = timers.periodic.apply(intervals);
        for (const int index : failed) {
            sch_logger->error("Cannot arm schedule timer {}", index);
        }
        return failed.size();
    };

    bool retryTimers = false;
    if (res) {
        client.scheduleRuleUpdateV2();
        if (stopping()) return timers.finish();
        if (!control.enabled() && confid.deploy_mode_ == "nohup") {
            do_daemon_check_init(config_path, sch_logger);
            if (stopping()) return timers.finish();
            sigevent sev_{};
            itimerspec time_spec_{};
            timer_t tid_{};
            sev_.sigev_notify = SIGEV_THREAD;
            sev_.sigev_notify_function = [](sigval value) {
                auto token = scheduleCallbackGate().tryEnter();
                if (!token) return;
                do_daemon_check(value);
            };
            sev_.sigev_notify_attributes = NULL;
            sev_.sigev_value.sival_ptr = &config_path;
            if (timer_create(CLOCK_REALTIME, &sev_, &tid_) == -1) {
                sch_logger->warn("timer_create process_check error ");
            } else {
                setItimespec(&time_spec_, 600, 0, 20, 0);
                if (timer_settime(tid_, 0, &time_spec_, nullptr) == -1) {
                    sch_logger->warn("timer_settime process_check error ");
                    timer_delete(tid_);
                } else {
                    timers.daemon = tid_;
                }
            }
        }
        if (stopping()) return timers.finish();
        auto failed = applyTimers();
        // With no armed timers there is no task to wake the queue for a retry.
        while (failed && failed == client.taskIntervals().size()) {
            if (bdw_runtime::wait_for_stop(stop.fd(), 1000)) return timers.finish();
            failed = applyTimers();
        }
        retryTimers = failed != 0;
    } else {
        sch_logger->warn(" onboard failure for register or start");

        exit(-1);
    }

    if (stopping()) return timers.finish();
    // Finish preparing each private HTTP client before any worker can receive a task.
    const auto &local = confid.getStaticConfig();
    const auto timeout = std::chrono::seconds(local.inv_timeout_sec);
    std::vector<std::unique_ptr<ScheduleTashHttp>> sessions;
    for (int i = 0; i < local.inv_workers; ++i) {
        if (stopping()) return timers.finish();
        sessions.emplace_back(std::make_unique<ScheduleTashHttp>(client_config_path));
    }
    if (stopping()) return timers.finish();
    PublishedSettings current(client.scheduleSettings());
    bdw_runtime::ScheduleMaintenance maintenance(stop);
    bdw_inv::InvestigationWorkers investigations(
        sessions.size(),
        [&sessions](std::size_t index) { return sessions[index]->fetchInvBatch(); },
        [&sessions, &current, timeout](std::size_t index, const std::string &agent,
                             const bdw_http::InvCommand &task) {
            const auto settings = current.snapshot();
            sessions[index]->applyInvestigationSettings(*settings);
            sessions[index]->runInvItem(agent, task, timeout);
        });

    ScheduleTashHttp reportClient(client_config_path);
    PeriodicReports reports(current, [&reportClient](int index, const ScheduleSettings &settings) {
        reportClient.applyReportSettings(settings);
        switch (index) {
            case 3:
                reportClient.scheduleFolderListInfoReport();
                break;
            case 4:
                reportClient.scheduleNetworkListInfoReport();
                break;
            case 5:
                reportClient.scheduleProcessListInfoReport();
                break;
            case 6:
                reportClient.scheduleTasksListInfoReport();
                break;
            case 7:
                reportClient.scheduleServiceListInfoReport();
                break;
            case 8:
                reportClient.scheduleTrafficListInfoReport();
                break;
        }
    });

    ScheduleStopWaiter waiter(stop, schedule_task_queue, investigations, reports);
    if (!maintenance.start(control, investigations, reports)) return EXIT_FAILURE;
    while (!stopping()) {
        const auto res_index = schedule_task_queue.wait_and_pop();
        // A closed queue can still return pending triggers. Only the worker queues drain.
        if (!res_index || stopping()) break;
        const int task_index = *res_index;
        sch_logger->info(" processing task_index: {}", task_index);
        if (stopping()) break;
        switch (task_index) {
            case 1:
//                doAgentCacheSyncTimer(client);
                break;
            case 2:
                client.scheduleRuleUpdateV2();
                current.publish(client.scheduleSettings());
                break;
            case 3:
            case 4:
            case 5:
            case 6:
            case 7:
            case 8:
                reports.request(task_index);
                break;
            case 9:
                investigations.request();
//                 doAgentTrafficListReportTimerIndex;

                break;

            case 10:
                client.monitorAgentStatusReport(::getpid());
                break;
            default:
                sch_logger->error(" error schedule  index {}", task_index);

                break;
        }
        // Reconcile even after an unchanged or failed download to retry any failed arm.
        if ((task_index == 2 || retryTimers) && !stopping()) {
            retryTimers = applyTimers() != 0;
        }
    }
    maintenance.join();
    waiter.join();
    timers.stop();
    investigations.join();
    reports.join();
    return exitState.result();
}
