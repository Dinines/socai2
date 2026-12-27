//
// Created by lychee on 25-1-6.
//

#ifndef BDW_CLE_PROCESS_INFO_H
#define BDW_CLE_PROCESS_INFO_H
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <limits>
#include <unistd.h>
#include <thread>
#include <chrono>
#include <ctime>
#include <sys/sysinfo.h>
#include "spdlogheader.h"


struct ProcessInfo {
    int pid;
    std::string comm;
    char state;
    int ppid;
    unsigned long utime;
    unsigned long stime;
    long rss;
    double cpuUsage;
    std::string start_time;
};

// Function declarations
unsigned long long getTotalCpuTime();
ProcessInfo getProcessInfo(int pid);
double calculateCpuUsage(const ProcessInfo& startInfo, const ProcessInfo& endInfo, unsigned long long startTotalCpuTime, unsigned long long endTotalCpuTime);
void printProcessInfo(const ProcessInfo& processInfo);

unsigned long long getTotalCpuTime() {
    std::ifstream file("/proc/stat");
    std::string line;
    std::getline(file, line);

    std::stringstream ss(line);
    std::string cpu;
    ss >> cpu; // Skip the 'cpu' prefix

    unsigned long long totalCpuTime = 0;
    unsigned long long time;
    while (ss >> time) {
        totalCpuTime += time; // Sum up all the CPU times
    }

    return totalCpuTime;
}
std::string get_process_start_time(int pid) {
    std::ifstream file("/proc/" + std::to_string(pid) + "/stat");
    if (!file.is_open()) {
        return "Failed to open file";
    }

    std::string line;
    std::getline(file, line);
    file.close();

    std::istringstream iss(line);
    std::vector<std::string> tokens;
    std::string token;
    while (iss >> token) {
        tokens.push_back(token);
    }

    if (tokens.size() < 22) {
        return "Invalid stat file format";
    }

    // 获取启动时间（单位：jiffies）
    unsigned long start_time_jiffies = std::stoul(tokens[21]);

    // 获取系统的jiffies到秒的转换因子
    struct sysinfo info;
    sysinfo(&info);
    unsigned long jiffies_per_second = sysconf(_SC_CLK_TCK);

    // 将jiffies转换为秒
    unsigned long start_time_seconds = start_time_jiffies / jiffies_per_second;

    // 获取系统启动时间（单位：秒）
    unsigned long uptime_seconds = info.uptime;

    // 计算进程启动时间（相对于系统启动时间）
    unsigned long process_start_time = uptime_seconds - start_time_seconds;

    // 将启动时间转换为本地时间
    std::time_t start_time = std::time(nullptr) - process_start_time;
    char buffer[80];
    std::strftime(buffer, sizeof(buffer), "%Y-%m-%d %H:%M:%S", std::localtime(&start_time));

    return std::string(buffer);
}
ProcessInfo getProcessInfo(int pid, std::string& name, std::shared_ptr<spdlog::logger>& logger) {
    ProcessInfo processInfo;
    std::string procStatPath = "/proc/" + std::to_string(pid) + "/stat";

    std::ifstream file(procStatPath);
    if (!file.is_open()) {
        logger->error(" process {}  with PID {} does not exist. ",name, pid);
        processInfo.pid = -1;
        processInfo.comm = name;
        processInfo.state = 'D';
        processInfo.rss = 0;
        processInfo.start_time = "0";
        return processInfo;
    }

    std::string line;
    std::getline(file, line);
    std::stringstream ss(line);

    // Extracting relevant information from /proc/[pid]/stat
    ss >> processInfo.pid;
    ss >> processInfo.comm;
    ss >> processInfo.state;
    ss >> processInfo.ppid;
    for (int i = 4; i < 13; ++i) ss.ignore(100, ' '); // Skip fields until utime
    ss >> processInfo.utime;
    ss >> processInfo.stime;
    for (int i = 15; i < 23; ++i) ss.ignore(100, ' '); // Skip fields until rss
    ss >> processInfo.rss;
    processInfo.start_time = get_process_start_time(pid);
    return processInfo;
}

double calculateCpuUsage(const ProcessInfo& startInfo, const ProcessInfo& endInfo, unsigned long long startTotalCpuTime, unsigned long long endTotalCpuTime) {
    unsigned long totalProcessTimeStart = startInfo.utime + startInfo.stime;
    unsigned long totalProcessTimeEnd = endInfo.utime + endInfo.stime;
    unsigned long long totalCpuTimeDiff = endTotalCpuTime - startTotalCpuTime;

    double cpuUsage = static_cast<double>(totalProcessTimeEnd - totalProcessTimeStart) / totalCpuTimeDiff * 100;
    return cpuUsage;
}

// Function to print process information
void printProcessInfo(const ProcessInfo& processInfo) {
    std::cout << "Process ID: " << processInfo.pid << std::endl;
    std::cout << "Command: " << processInfo.comm << std::endl;
    std::cout << "State: " << processInfo.state << std::endl;
    std::cout << "Parent Process ID: " << processInfo.ppid << std::endl;
    std::cout << "User Mode Time: " << processInfo.utime << std::endl;
    std::cout << "Kernel Mode Time: " << processInfo.stime << std::endl;
    std::cout << "Resident Set Size: " << processInfo.rss << std::endl;
    std::cout << "CPU Usage: " << processInfo.cpuUsage << "%" << std::endl;
}
#endif //BDW_CLE_PROCESS_INFO_H
