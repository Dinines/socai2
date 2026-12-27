//
// Created by lychee on 24-7-8.
//

#ifndef BDW_CLE_CHECK_PROCESS_STATUS_H
#define BDW_CLE_CHECK_PROCESS_STATUS_H

#include "proc_reader.h"
#include <filesystem>
#include <string>
#include <fcntl.h>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
//#include "http_stru.h"
//#include "spdlogheader.h"

#define BDW_CLIENT " ./bdw_client "
#define BDW_DAEMON "./bdw_daemon "
#define BDW_SCH "./bdw_sch "
#define BDW_SHELL "./bdw_shell "
#define NOHUP_p " daemon"

#include <fstream>
#include <iostream>

inline std::string exec_by_cpp(const std::string &command_src, std::shared_ptr<spdlog::logger> &daily_logger, const std::string &arg = "") {
    // 验证和转义输入，防止命令注入
    if (command_src.find(";") != std::string::npos || command_src.find("`") != std::string::npos) {
        daily_logger->warn("Invalid characters in command {}", command_src);
    }
    daily_logger->info("exec bash command : {} : {}", command_src, arg);
    std::string result;
    std::string command;

    if (command_src.find("%s") != std::string::npos) {
        // 手动实现简单的字符串格式化
        size_t pos = command_src.find("%s");
        command = command_src.substr(0, pos) + arg + command_src.substr(pos + 2);
    } else {
        command = command_src;
    }

    FILE* pipe = popen(command.c_str(), "r");
    if (!pipe) {
        daily_logger->error("Failed to execute command: {}, errno: {}", command, errno);
        return "";
    }

    char buffer[1024]; // 使用更大的缓冲区
    while (fgets(buffer, sizeof(buffer), pipe)) {
        result += buffer;
    }

    int returnCode = pclose(pipe);
    if (returnCode == -1) {
        daily_logger->error("Error closing pipe for command: {}, errno: {}", command, errno);
    }
    return result;
}
bool check_process_cpu_usage(int pid, int percentage) {
    return true;
}

bool check_process_memory_usage(int pid, int threshold_kb, float threshold_percentage, long machine_all,
                                std::shared_ptr<spdlog::logger> &daily_logger) {
//        auto all = getTotalSystemMemory();


    auto target_used = getProcessRSS(pid);
    float target_used_perc = float(float(target_used) / float(machine_all));
    daily_logger->warn(" pid {} rss-usage :{} kb", pid, target_used);
    if (target_used > threshold_kb || (target_used_perc > threshold_percentage)) {
        std::string cmd = "cat /proc/" + std::to_string(pid) + "/status";
        std::string res =exec_by_cpp(cmd, daily_logger);
        daily_logger->error("OOM killer. pid {} too many memory used. {}kb / {}kb.\n\t {}", pid, target_used,
                            machine_all, res);
        if (kill(pid, SIGKILL) == 0) {
            daily_logger->warn("OOM killer. pid {} killed succ.", pid);
            return false;

        } else {
            daily_logger->error("OOM  killer. pid {} killed failed.", pid);
            return true;


        }
    }

    return true;
}

bool check_process_alive_and_memory(int pid, long host_memory, std::shared_ptr<spdlog::logger> &daily_logger) {

    auto file_entry = std::filesystem::directory_entry("/proc/" + std::to_string(pid) + "/cmdline");

    if (!file_entry.exists()) {
        daily_logger->warn(" pid {} not exist;", pid);
        return false;
    } else {
        return check_process_memory_usage(pid, 1048576, 0.2, host_memory, daily_logger);
    }


}


void run_client(const std::string &config_folder, long host_memory, std::shared_ptr<spdlog::logger> &daily_logger) {

    std::ifstream fin("/var/run/bdw_client.pid");
    std::string line = "-1";
    try {
        std::getline(fin, line);
    } catch (...) {
        daily_logger->error("getline err /var/run/bdw_client.pid");

    }
    daily_logger->info("/var/run/bdw_client.pid {} {}", __LINE__, line);
    fin.close();
    try {
        if (line.empty()) {
            line = "-1";
        }
        int pid_ = std::stoi(line);
        auto res = check_process_alive_and_memory(pid_, host_memory, daily_logger);
        if (!res) {
            std::string cmd = std::string(BDW_CLIENT) + config_folder + std::string(NOHUP_p);
            std::string sure_killall("ps -aux |grep bdw_client |grep -v grep| awk '{print $2}' |xargs kill -9");
//            exec_by_cpp(sure_killall);
           exec_by_cpp(sure_killall, daily_logger);
            daily_logger->info("clear all exec cmd  run_client {} ", cmd);
           exec_by_cpp(cmd, daily_logger);

//            exec_by_cpp(cmd);
        }
    } catch (std::exception const &e) {
        daily_logger->error("load bdw_client.pid error {} {}", line, e.what());

        return;
    }


}

void run_daemon(const std::string &config_folder, long host_memory, std::shared_ptr<spdlog::logger> &daily_logger) {

    std::ifstream fin("/var/run/bdw_daemon.pid");
    std::string line;
    try {
        std::getline(fin, line);
    } catch (...) {
        daily_logger->error("getline err /var/run/bdw_daemon.pid");

    }
    daily_logger->info("/var/run/bdw_daemon.pid {} ", line);

    fin.close();
    try {
        if (line.empty()) {
            line = "-1";

        }
        int pid_ = std::stoi(line);
        auto res = check_process_alive_and_memory(pid_, host_memory, daily_logger);
        if (!res) {
            std::string cmd = std::string(BDW_DAEMON) + config_folder + std::string(NOHUP_p);
            std::string sure_killall("ps -aux |grep bdw_daemon |grep -v grep| awk '{print $2}' |xargs kill -9");
           exec_by_cpp(sure_killall, daily_logger);

            daily_logger->info("clear all and exec cmd  run_daemon {} ", cmd);

           exec_by_cpp(cmd, daily_logger);
        }
    } catch (std::exception const &e) {
        daily_logger->error("load bdw_daemon.pid error {} {}", line, e.what());

        return;
    }


}

void run_sch(std::string config_folder, long host_memory, std::shared_ptr<spdlog::logger> &daily_logger) {


    std::ifstream fin("/var/run/bdw_sch.pid");
    std::string line;
    try {
        std::getline(fin, line);
    } catch (...) {
        daily_logger->error("getline err /var/run/bdw_sch.pid");

    }
    daily_logger->info("/var/run/bdw_sch.pid {} ", line);

    fin.close();
    try {
        if (line.empty()) {
            line = "-1";
        }
        int pid_ = std::stoi(line);
        auto res = check_process_alive_and_memory(pid_, host_memory, daily_logger);
        if (!res) {
            std::string cmd = std::string(BDW_SCH) + config_folder + std::string(NOHUP_p);
            std::string sure_killall("ps -aux |grep bdw_sch |grep -v grep| awk '{print $2}' |xargs kill -9");

           exec_by_cpp(sure_killall, daily_logger);
            daily_logger->info("clear all and exec cmd  run_sch {} ", cmd);

           exec_by_cpp(cmd, daily_logger);


        }
    } catch (std::exception const &e) {
        daily_logger->error("load bdw_sch.pid error {} {}", line, e.what());

        return;
    }

}

//void run_shell(std::string config_folder, long host_memory, spdlog::logger&logger) {
//
//
//    std::ifstream fin("/var/run/bdw_shell.pid");
//    std::string line;
//    try {
//        std::getline(fin, line);
//    } catch (...) {
//        logger_daily_console.error("getline err /var/run/bdw_shell.pid");
//
//    }
//    logger_daily_console.info("/var/run/bdw_shell.pid {} ", line);
//
//    fin.close();
//    try {
//        if (line.empty()) {
//            line = "-1";
//        }
//        int pid_ = std::stoi(line);
//        auto res = check_process_alive_and_memory(pid_, host_memory);
//        if (!res) {
//            std::string cmd = std::string(BDW_SHELL) + config_folder + std::string(NOHUP_p);
//            std::string sure_killall("ps -aux |grep bdw_shell |grep -v grep| awk '{print $2}' |xargs kill -9");
//            exec_by_cpp(sure_killall);
//            logger_daily_console.info("clear all and exec cmd  run_shell {} ", cmd);
//
//            exec_by_cpp(cmd);
//
//        }
//    } catch (std::exception const &e) {
//        logger_daily_console.error("load bdw_shell.pid error {} {}", line, e.what());
//
//        return;
//    }
//
//}

//static void do_process_check(union sigval sv) {
//    std::string *info = static_cast<std::string *>(sv.sival_ptr);
//    long host_memory = getTotalSystemMemory();
//    std::this_thread::sleep_for(std::chrono::seconds(5));
//    run_client(*info,host_memory);
//    std::this_thread::sleep_for(std::chrono::seconds(5));
//
//
//    run_daemon(*info,host_memory);
//    std::this_thread::sleep_for(std::chrono::seconds(5));
//
//    run_sch(*info,host_memory);
//    std::this_thread::sleep_for(std::chrono::seconds(5));
//    run_shell(*info,host_memory);
//    std::this_thread::sleep_for(std::chrono::seconds(5));
//    logger_daily_console.info("do_process_check end");
//    logger_daily_console.flush();
//}
static void do_daemon_check(union sigval sv) {
    logger_daily_console->info("do_daemon_check start");

    std::string *info = static_cast<std::string *>(sv.sival_ptr);
    long host_memory = getTotalSystemMemory();


    run_daemon(*info, host_memory, logger_daily_console);
//    std::this_thread::sleep_for(std::chrono::seconds(5));

    logger_daily_console->info("bdw_client do_daemon_check end");
    logger_daily_console->flush();
}

static void do_bdw_svc_check(union sigval sv) {

    std::string *info = static_cast<std::string *>(sv.sival_ptr);
    long host_memory = getTotalSystemMemory();
    std::this_thread::sleep_for(std::chrono::seconds(5));
    run_client(*info, host_memory, logger_daily_console);
    std::this_thread::sleep_for(std::chrono::seconds(5));


    run_sch(*info, host_memory, logger_daily_console);
    std::this_thread::sleep_for(std::chrono::seconds(5));
//    run_shell(*info,host_memory);
//    std::this_thread::sleep_for(std::chrono::seconds(5));
    logger_daily_console->info("do_bdw_svc_check end");
    logger_daily_console->flush();
}

static void do_bdw_svc_check_init(const std::string &config_folder, std::shared_ptr<spdlog::logger> &daily_logger) {


    daily_logger->info("do_bdw_svc_check_init");
//    std::string *info = static_cast<std::string *>(sv.sival_ptr);
    long host_memory = getTotalSystemMemory();
    std::this_thread::sleep_for(std::chrono::seconds(5));
    run_client(config_folder, host_memory, daily_logger);
    std::this_thread::sleep_for(std::chrono::seconds(5));


    run_sch(config_folder, host_memory, daily_logger);
    std::this_thread::sleep_for(std::chrono::seconds(5));
//    run_shell(config_folder,host_memory);
//    std::this_thread::sleep_for(std::chrono::seconds(5));
    daily_logger->info("do_bdw_svc_check end");
    daily_logger->flush();
}

static void do_daemon_check_init(std::string config_folder, std::shared_ptr<spdlog::logger> &daily_logger) {

    daily_logger->info("do_daemon_check_init start, working folder {}", config_folder);
    long host_memory = getTotalSystemMemory();

    run_daemon(config_folder, host_memory, daily_logger);


    daily_logger->info("do_daemon_check_init end");

}

#endif //BDW_CLE_CHECK_PROCESS_STATUS_H
