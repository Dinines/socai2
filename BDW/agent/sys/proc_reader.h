//
// Created by lychee on 24-7-15.
//

#ifndef BDW_CLE_PROC_READER_H
#define BDW_CLE_PROC_READER_H
#include <iostream>
#include <fstream>
#include <string>

#include <vector>
#include <sstream>
#include <unistd.h>
#include "spdlogheader.h"
//int64_t getCpuUsage(pid_t pid){
//    std::string path = "/proc/" + std::to_string(pid) + "/stat";
//    std::ifstream file(path);
//
//    if (!file.is_open()) {
//        std::cerr << "Failed to open " << path << std::endl;
//        return 0;
//    }
//
//    std::string line;
//    std::getline(file, line);
//    file.close();
//
//    std::istringstream iss(line);
//    std::vector<std::string> stats((std::istream_iterator<std::string>(iss)),
//                                   std::istream_iterator<std::string>());
//
//    long utime = std::stol(stats[13]);
//    long stime = std::stol(stats[14]);
//
//    long total_time = utime + stime;
//    long clock_ticks = sysconf(_SC_CLK_TCK);
//
//    double cpu_usage = ((double)total_time / clock_ticks);
//
//    std::cout << "CPU Usage: " << cpu_usage << " seconds" << std::endl;
//    return 0;
//}

std::vector<std::string> split(const std::string &str, char delimiter) {
    std::vector<std::string> tokens;
    std::string token;
    std::istringstream tokenStream(str);
    while (std::getline(tokenStream, token, delimiter)) {
        tokens.push_back(token);
    }
    return tokens;
}

int getProcessRSS(pid_t pid) {
//    auto logger = spdlog::get("process_logger");
    std::ifstream stat_file("/proc/" + std::to_string(pid) + "/stat");
    if (!stat_file.is_open()) {
        logger_daily_console->error("Failed to open /proc/ {} /stat" , pid);
        return -1;
    }

    std::string line;
    std::getline(stat_file, line);
    stat_file.close();

    std::vector<std::string> stats = split(line, ' ');
    if (stats.size() < 24) {
        logger_daily_console->error("Failed to parse /proc/ {} /stat" , pid);

        return -1;
    }

    long rss = std::stol(stats[23]);
    long page_size_kb = sysconf(_SC_PAGESIZE) / 1024;
    long rss_kb = rss * page_size_kb;

    return rss_kb;
}
long getTotalSystemMemory() {
    std::ifstream meminfo("/proc/meminfo");
    std::string line;
    long totalMemory = 0;

    while (std::getline(meminfo, line)) {
        if (line.find("MemTotal:") == 0) {
            totalMemory = std::stol(line.substr(line.find_first_of("1234567890")));
            break;
        }
    }

    return totalMemory; // 单位是KB
}

#endif //BDW_CLE_PROC_READER_H
