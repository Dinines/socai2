//
// Created by lychee on 24-10-23.
//

#ifndef BDW_CLE_AGENT_MONITOR_H
#define BDW_CLE_AGENT_MONITOR_H
#include "proc_reader.h"
#include "spdlogheader.h"
#include <iostream>
#include <fstream>
#include <unistd.h>
#include <string>
//#include <grpc/grpc.h>
#include "process_info.h"
#include "http_stru.h"
//#include "bdw_report.grpc.pb.h"
//#include "schedule_check/system_command_exec.h"
//using bdw_report::bdw_svc;
#include "heartbeat_sample.hpp"

inline void check_agent_statusV2(bdw_http::BdwStatus& report,
                                 std::shared_ptr<spdlog::logger>&, pid_t scheduler = 0) {
    const auto host = bdw_heartbeat::readHost();
    const auto append = [&](const std::optional<bdw_heartbeat::Sample>& sample) {
        if (!sample) return; // Absent role maps to NULL in agent_heartbeat.
        auto& status = report.status.emplace_back();
        status.pid = sample->pid;
        status.name = sample->comm;
        status.status = sample->state;
        status.start_at = sample->startAt;
        status.memory = sample->rssKiB;
        status.cpu = sample->cpuPercent;
        status.detail = sample->detail;
    };
    append(bdw_heartbeat::collector("/var/run/bdw_client.pid", host));
    const auto self = ::getpid();
    if (!scheduler || scheduler == self)
        append(bdw_heartbeat::sample(self, "bdw_sch", host));
}
#endif //BDW_CLE_AGENT_MONITOR_H
