//
// Created by lychee on 25-3-17.
//

#ifndef BDW_HTTP_BASH_HISTORY_H
#define BDW_HTTP_BASH_HISTORY_H

#include "../sys/lazy_logger.h"
#include <filesystem>
#include <fstream>
#include <string>
#include <map>
#include <regex>
#include "thread_queue.h"
#include "alert_enqueue.h"
#include "stop_wait.h"
#include "http_stru.h"
#include "nlohmann/json.hpp"
#include "spdlog/sinks/rotating_file_sink.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "spdlog/spdlog.h"
#include "re2match.h"
#include "command_match.hpp"
namespace command_history {
    inline constexpr bdw_log::LazyLogger command_watch_logger{[]() -> bdw_log::LoggerPtr& {
        static auto instance = spdlog::rotating_logger_mt("command_watch_logger", "logs/command_watch_logger.log", 1048576 * 20, 3);
        return instance;
    }};

    bool reopen_stream(std::string name, std::ifstream &fin, int &tell_g_off) {
        static int reopen_count = 0;
        if (fin.eof()) {
            if (reopen_count % 2000 == 0) {
                command_watch_logger->info("eof & sleep and wait for a while , curr offset {}", tell_g_off);

            }
            fin.clear();
            ++reopen_count;

            return true;

        }
        return false;
    }

    void detect_command_history_until_stopped(threadsafe_queue<bdw_http::AlertReport> &alert_queue,
                                              int stop_fd) {
        if (bdw_runtime::wait_for_stop(stop_fd, 0)) {
            return;
        }
        static bdw_queue::AlertEnqueuer enqueuer("RealTimeCommand");
        command_watch_logger->flush_on(spdlog::level::info);

        std::string bash_file_name = "/tmp/history.log";
        std::filesystem::directory_entry log_file_entry(bash_file_name);
        while (!(log_file_entry.exists() && log_file_entry.is_regular_file())) {
            command_watch_logger->error("bash file {} does not exist", bash_file_name);
            if (bdw_runtime::wait_for_stop(stop_fd, 20 * 1000)) {
                return;
            }
            log_file_entry.refresh();
        }

        std::string offset_file_name = "offset.txt";
        std::string line;
        std::ifstream fin(bash_file_name);
        int tellg_offset = 0;
        std::ifstream fin_offset(offset_file_name);
        std::getline(fin_offset, line);
        command_watch_logger->info("read offset offset {}", line);
        fin_offset.close();
        if (line.size() > 0) {
            line = line.substr(0, line.find("#"));
            try {
                tellg_offset = std::stoi(line);
            } catch (...) {
                command_watch_logger->error("error offset line {}", line);
                tellg_offset = 0;
            }

        }
        command_watch_logger->info("start read log file form offset {}", tellg_offset);
        fin.seekg(0, std::ios::end);
        std::streamoff max_off = fin.tellg();
        if (max_off < tellg_offset) {
            command_watch_logger->warn("history offset is {}. max offset {}, start from 0", tellg_offset, max_off);
            tellg_offset = 0;
        }

        fin.seekg(tellg_offset, std::ios::beg);
        if (!fin) {
            return;
        }
        std::ofstream fo_offset(offset_file_name, std::ios::out);
        while (true) {
            // Commit the preceding line before stopping or reading the next one.
            const auto position = fin.tellg();
            if (position == std::streampos(-1)) {
                return;
            }
            tellg_offset = position;
            fo_offset.seekp(std::ios::beg);
            fo_offset << tellg_offset << "#";
            fo_offset.flush();
            if (bdw_runtime::wait_for_stop(stop_fd, 0)) {
                return;
            }

            std::getline(fin, line);
            if (fin.bad() || (fin.fail() && !fin.eof())) {
                return;
            }
            if (fin.eof()) {
                if (bdw_runtime::wait_for_stop(stop_fd, 3 * 1000)) {
                    return;
                }
                reopen_stream(bash_file_name, fin, tellg_offset);
                if (!line.empty()) {
                    // The writer has yet to finish this line.
                    fin.seekg(position);
                }
            } else {
                if (line.size()<=9) continue;
                try {
                    const auto text=line.substr(9);
                    const auto args=command_ds::split_command_args(common_func::lstrip(text));
                    const auto rules=re2match::instance().snapshot();
                    if (!rules) continue;
                    auto event=bdw_commands::match(*rules,args,&text);
                    if (event) enqueuer.submit(alert_queue,std::move(*event),*command_watch_logger);
                } catch (...) {
                    command_watch_logger->error("History rule evaluation failed");
                }
            }
        }
    }

    void detect_command_history(threadsafe_queue<bdw_http::AlertReport> &alert_queue) {
        detect_command_history_until_stopped(alert_queue, -1);
    }
}
#endif //BDW_HTTP_BASH_HISTORY_H
