//
// Created by lychee on 24-5-9.
//

#ifndef BGW_SVC_SCHEDULE_TASK_EMITTER_H
#define BGW_SVC_SCHEDULE_TASK_EMITTER_H

#include <iostream>
#include <thread>
#include <signal.h>
#include <time.h>
#include <mutex>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>
//#include "pfifo/pfifo.h"
#include "confid.h"
#include "nlohmann/json.hpp"
#include "periodic_queue.h"
#include "periodic_timers.h"
#include "schedule_callback_gate.h"
#include "schedule_exit.h"
#include "spdlogheader.h"
//#include "grpc/schedule_task_grpc.h"
//#include "grpc/sqlite_store.h"
#include <map>
#include <atomic>
#include "sch_logger.h"
#include <iostream>
#include <filesystem>
#include <chrono>
#include <ctime>
#include <iomanip>

namespace fs = std::filesystem;
namespace ch = std::chrono;

bool isFileModifiedWithin5Minutes(const std::string& filePath) {
    try {
        // 获取文件最后修改时间
        auto ftime = fs::last_write_time(filePath);

        // 转换为 time_t 类型
        auto sctp = ch::time_point_cast<ch::system_clock::duration>(
                ftime - fs::file_time_type::clock::now() + ch::system_clock::now());
        std::time_t fileTime = ch::system_clock::to_time_t(sctp);

        // 获取当前时间
        std::time_t now = ch::system_clock::to_time_t(ch::system_clock::now());

        // 计算时间差（秒）
        double diffSeconds = std::difftime(now, fileTime);

        // 判断是否在 5 分钟内（300 秒）
        return (diffSeconds >= 0) && (diffSeconds <= 300);
    }
    catch (const fs::filesystem_error& e) {
        std::cerr << "文件操作错误: " << e.what() << std::endl;
        return false;
    }
}

using json = nlohmann::json;

inline PeriodicQueue schedule_task_queue;


//static void doAgentRuleUpdateTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentRuleUpdateTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleRuleUpdateV2();
//}
//
//static void doAgentCacheSyncTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentCacheSyncTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//    std::string path = "alert.db";
//    Sqlite3Wrapper sql_client(path);
//    sql_client.createTableAlert();
//    sql_client.selectAlertInfo2(client_sync);
//    getDbVacuum(path);
//}
// void doAgentCacheSyncTimer(ScheduleTaskGrpc& client_sync) {
////    auto logger = spdlog::get("process_logger");
//
//    logger->info("starting doAgentCacheSyncTimer");
//
//    logger->flush();
//    std::string path = "alert.db";
//    Sqlite3Wrapper sql_client(path);
//    sql_client.createTableAlert();
//    sql_client.selectAlertInfo2(&client_sync);
//    getDbVacuum(path,logger);
//
//}
//static void doAgentScheduleFolderListReportTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentScheduleFolderListReportTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleFolderListInfoReport();
//}
//
//static void doAgentScheduleServiceListReportTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentScheduleServiceListReportTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleServiceListInfoReport();
//}
//
//static void doAgentScheduleProcessListReportTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentScheduleProcessListReportTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleProcessListInfoReport();
//}
//
//static void doAgentScheduleTasksListReportTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentScheduleTasksListReportTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleTasksListInfoReport();
//}
//
//static void doAgentScheduleNetworkListReportTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentScheduleNetworkListReportTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleNetworkListInfoReport();
//}
//
//static void doAgentTrafficListReportTimer(union sigval sv) {
//    schedule_logger->info("starting doAgentTrafficListReportTimer");
//    logger->info("starting doAgentTrafficListReportTimer");
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleTrafficListInfoReport();
//}
//static void doAgentTrafficListReportTimer_test(union sigval sv) {
//    schedule_logger->info("starting doAgentTrafficListReportTimer");
//
//    schedule_logger->flush();
//    ScheduleTaskGrpc *client_sync = static_cast<ScheduleTaskGrpc *>(sv.sival_ptr);
//
//    client_sync->scheduleTrafficListInfoReport_test();
//}
//static void writeScheduleTaskToPMsg(union sigval sv) {
//    scheduletask_to_emit *info = static_cast<scheduletask_to_emit *>(sv.sival_ptr);
//    std::string mq_name = SCHEDULE_FIFO;
//    std::string uuid;
//    gen_uuid(uuid);
//    strcpy(info->uuid, uuid.c_str());
//    info->source = 0;
//    FifoClientForWrite pmsg{mq_name};
//    pmsg.fifo_send(*info);
////    info->uuid =
//    logger->info("writeScheduleTaskToPMsg ind:{}, {} by {}", info->task_ind, info->path, info->freq);
//    pmsg.close_fifo();
//
//
//}
void addAgentScheduleQueue(union sigval sv) {
    const auto token = scheduleCallbackGate().tryEnter();
    if (!token) {
        return;
    }

    const int index = sv.sival_int;
    sch_logger->info(" adding task for {}", index);

    schedule_task_queue.push(index);
    // Count timer firings even when the pending traffic report was coalesced.
    if (index == 8) {
        if (const auto count = scheduleExit().trafficCheck()) {
            const auto value = *count;
            std::ifstream fin("/var/run/bdw_daemon.pid");
            std::string line = "-1";
            try {
                std::getline(fin, line);
            } catch (...) {
                sch_logger->error("getline err /var/run/bdw_daemon.pid {}",value);

            }
            sch_logger->info(" addAgentScheduleQueue traffic count {} /var/run/bdw_daemon.pid {} {}", value,__LINE__, line);
            sch_logger->flush();
            fin.close();
            try {
                if (line.empty()) {
                    line = "-1";
                }
                int pid_ = std::stoi(line);
                auto file_entry = std::filesystem::directory_entry("/proc/" + std::to_string(pid_) + "/cmdline");

                if (!file_entry.exists()) {
                    sch_logger->error("bdw_daemon pid {} not exist; error happened", pid_);

                } else {
                    if(isFileModifiedWithin5Minutes("./logs/daemon.log")&&std::filesystem::directory_entry("bdw_daemon").is_regular_file()&&std::filesystem::directory_entry("bdw_client").is_regular_file() && std::filesystem::directory_entry("bdw_sch").is_regular_file()){
                        sch_logger->info("bdw_sch requesting regular restart");
                        scheduleExit().requestRestart();
                    }

                }

            } catch (std::exception const &e) {
                sch_logger->error("load bdw_client.pid error {} {}", line, e.what());

            }


        }

    }
}



void setItimespec(struct itimerspec *tsp, int interval_sec, int interval_nsec, int first_sec, int first_nsec) {
    tsp->it_value.tv_sec = first_sec;
    tsp->it_value.tv_nsec = first_nsec;
    tsp->it_interval.tv_sec = interval_sec;
    tsp->it_interval.tv_nsec = interval_nsec;
}

#endif //BGW_SVC_SCHEDULE_TASK_EMITTER_H
