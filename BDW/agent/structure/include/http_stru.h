//
// Created by lychee on 25-2-24.
//
//#prog
#ifndef BDW_CLE_HTTP_STRU_H
#define BDW_CLE_HTTP_STRU_H

#include <iostream>
#include <vector>
#include <string>
#include <optional>
#include <array>
#include <cstdint>
#include <sys/time.h>
#include <time.h>
#include <fstream>
#include <cstdio>
#include <cstdlib>
#include <sstream>
#include <memory>
#include <cstring>
#include <sys/ioctl.h>
#include <unistd.h>


#include "spdlog/spdlog.h"
#include "nlohmann/json.hpp"
//#include <boost/process.hpp>
//#include <boost/format.hpp>
#include <ifaddrs.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <cstring>
//#include <boost/format.hpp>
#include <string>
#include <array>
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <sys/socket.h>
#include <net/if.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <iostream>
#include <cstdio> // snprintf
#include <unordered_set>
#define LEFTSTRIP 0
#define RIGHTSTRIP 1
#define BOTHSTRIP 2
using json = nlohmann::json;

namespace common_func {

    inline bool stringTimeToInt(const std::string& t, int& seconds) {
        if (t.empty()) {
            return false;
        }

        size_t spacePos = t.find(" ");
        if (spacePos == std::string::npos) {
            try {
                seconds = std::stoi(t);
                return true;
            } catch (...) {
                return false;
            }
        } else {
            std::string unitStr = t.substr(spacePos + 1);
            static const std::unordered_map<std::string, int> unitMap = {
                    {"h", 3600},
                    {"m", 60},
                    {"s", 1}
            };
            auto unitIt = unitMap.find(unitStr);
            if (unitIt == unitMap.end()) {
                return false;
            }

            std::string basisStr = t.substr(0, spacePos);
            try {
                seconds = std::stoi(basisStr) * unitIt->second;
                return true;
            } catch (...) {
                return false;
            }
        }
    }
    inline std::string do_strip(const std::string &str, int striptype, const std::string &chars) {
        std::string::size_type strlen = str.size();
        std::string::size_type charslen = chars.size();
        std::string::size_type i, j;

        //默认情况下，去除空白符
        if (0 == charslen) {
            i = 0;
            //去掉左边空白字符
            if (striptype != RIGHTSTRIP) {
                while (i < strlen && ::isspace(str[i])) {
                    i++;
                }
            }
            j = strlen;
            //去掉右边空白字符
            if (striptype != LEFTSTRIP) {
                j--;
                while (j >= i && ::isspace(str[j])) {
                    j--;
                }
                j++;
            }
            return str;
        } else {
            //把删除序列转为c字符串
            const char *sep = chars.c_str();
            i = 0;
            if (striptype != RIGHTSTRIP) {
                //memchr函数：从sep指向的内存区域的前charslen个字节查找str[i]
                while (i < strlen && memchr(sep, str[i], charslen)) {
                    i++;
                }
            }
            j = strlen;
            if (striptype != LEFTSTRIP) {
                j--;
                while (j >= i && memchr(sep, str[j], charslen)) {
                    j--;
                }
                j++;
            }
            //如果无需要删除的字符
            if (0 == i && j == strlen) {
                return str;
            } else {
                return str.substr(i, j - i);
            }
        }

    }

    inline std::string strip(const std::string &str, const std::string &chars = " ") {
        return do_strip(str, BOTHSTRIP, chars);
    }

    inline std::string lstrip(const std::string &str, const std::string &chars = " ") {
        return do_strip(str, LEFTSTRIP, chars);
    }

    inline std::string rstrip(const std::string &str, const std::string &chars = " ") {
        return do_strip(str, RIGHTSTRIP, chars);
    }

    inline std::string url_encode(const std::string &value) {
        std::ostringstream escaped;
        escaped.fill('0');
        escaped << std::hex;

        for (std::string::const_iterator i = value.begin(), n = value.end(); i != n; ++i) {
            std::string::value_type c = (*i);

            // Keep alphanumeric and other accepted characters intact
            if (isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
                escaped << c;
                continue;
            }

            // Any other characters are percent-encoded
            escaped << std::uppercase;
            escaped << '%' << std::setw(2) << int((unsigned char) c);
            escaped << std::nouppercase;
        }

        return escaped.str();
    }

//    inline int stringTimeToInt(std::string t, int &code) {
//
//        int i = -1;
//        if (t.find(" ") == std::string::npos) {
//            try {
//                i = std::atoi(t.c_str());
//            } catch (std::exception const &e) {
//                code = -1;
////                exit(0);
//            }
//        } else {
//            int unit = 0;
//            if (t.find("h") != std::string::npos) {
//                unit = 3600;
//            }
//            if (t.find("m") != std::string::npos) {
//                unit = 60;
//            }
//            if (t.find("s") != std::string::npos) {
//                unit = 1;
//            }
//            int basis = 0;
//            try {
//                basis = std::stoi(t.substr(0, t.find(" ")));
//            } catch (std::exception const &e) {
//
//                code = -2;
//            }
//            i = basis * unit;
//        }
//        return i;
//    }

    inline void trim_head_tail(std::string &src_str, char character) {
// func
// input=>
// 字符串
// 字符串
// res=> void
//
// desc:
// 若para2出现在para1的开头与结尾,则删除para2
//
        if (src_str.size() <= 0) return;
        int start, end;
        start = end = 0;
        start = src_str.find_first_not_of(character);
        end = src_str.find_last_not_of(character);

        if (end <= start) {
            src_str = "";
            return;
        }
        src_str = std::move(src_str.substr(start, end - start + 1));
//  src_str = std::move(src_str.substr(0, src_str.size() - end));
    }

    inline int find_char_n(std::string &src_str, char character, int n) {
// func
// input=>
// 字符串
// 需要判断的字符
// 第n次
// res=> int
//
// desc:
// 判断字符char在字符串中那个第n次出现的位置
// 若不存在返货-1
        int k = 0;
        if (n <= 0 || src_str.size() <= 0) return -1;
        for (int i = 0; i < src_str.size(); ++i) {
            if (src_str[i] == character) {
                ++k;
                if (k == n) {
                    return i;
                }
            }
        }

        return -1;
    }

    inline void camel_case_to_underline(std::string &input) {
        int flag = 1;
        std::string res;
        res.clear();
        for (auto u: input) {
            if (u <= 'Z' && u >= 'A' && flag) {
                res.push_back(u - 'A' + 'a');
                flag = 0;
            } else if (u <= 'Z' && u >= 'A' && !flag) {
                res.push_back('_');
                res.push_back(u - 'A' + 'a');
            } else {
                res.push_back(u);
            }
        }
        input.clear();
        input = std::move(res);
    }

    inline void remove_last_comma(std::string &input) {
        if (input.find_last_of(",") == input.size() - 1) {
            input = input.substr(0, input.size() - 1);
        }
    }

    inline bool endswith(std::string &input, char sp) {
        return input.find_last_of(sp) == (input.size() - 1) && input.length() > 0;
    }

    inline static int64_t now() {
#ifndef _MSC_VER
        struct timeval tv;
        gettimeofday(&tv, NULL);
        return ((int64_t) tv.tv_sec * 1000) + (tv.tv_usec / 1000);
#else
#error "now() not implemented "
#endif
    }

    inline void replaceString(std::string &subject, const std::string &search, const std::string &replace) {
        size_t pos = 0;
        while ((pos = subject.find(search, pos)) != std::string::npos) {
            subject.replace(pos, search.length(), replace);
            pos += replace.length();
        }
    }

    inline  std::vector<std::string> split_string(std::string &input_string, char sep) {
        std::vector<std::string> res;
        std::stringstream ss(input_string);
        std::string item;
        while (getline(ss, item, sep)) {
            res.push_back(item);
        }
        return res;

    }

    inline bool from_raw_string_to_hs_rule(std::string &input_string) {

        std::string sea1 = ".";
        std::string rep1 = "\\.";
        std::string sea2 = "*";
        std::string rep2 = "\\d{1,3}";

        replaceString(input_string, sea1, rep1);
        replaceString(input_string, sea2, rep2);

        return true;
    }

    inline bool getIpAddressFromName(std::string name, std::vector<std::string> &ip_address) {
        char ip[INET_ADDRSTRLEN];
        struct ifaddrs *addrs, *tmp;

        if (getifaddrs(&addrs) == -1) {

            exit(1);
            return false;
        }
        for (tmp = addrs; tmp != nullptr; tmp = tmp->ifa_next) {

            if (tmp->ifa_addr == nullptr || tmp->ifa_addr->sa_family != AF_INET) continue;
            if (strcmp(tmp->ifa_name, name.c_str()) == 0) {
                struct sockaddr_in *ipv4 = reinterpret_cast<struct sockaddr_in *>(tmp->ifa_addr);

                if (inet_ntop(AF_INET, &(ipv4->sin_addr), ip, INET_ADDRSTRLEN) == nullptr) {
                    std::cout << " failed convert" << std::endl;
                } else {

                    ip_address.push_back(ip);
                }

//            break;
            }
        }
        freeifaddrs(addrs);
        return !ip_address.empty();
    }
    inline std::string getIpAddressFromName(const std::string& name) {
        std::string ip = "0.0.0.-1"; // 默认IP地址

        try {
            struct ifaddrs *addrs = nullptr;
            if (getifaddrs(&addrs) == -1) {
                std::cerr << "Error getting interface addresses" << std::endl;
                return ip;
            }

            for (struct ifaddrs *tmp = addrs; tmp != nullptr; tmp = tmp->ifa_next) {
                if (tmp->ifa_addr == nullptr || tmp->ifa_addr->sa_family != AF_INET) continue;
                if (name.empty() || strcmp(tmp->ifa_name, name.c_str()) == 0) {
                    struct sockaddr_in *ipv4 = reinterpret_cast<struct sockaddr_in*>(tmp->ifa_addr);
                    char buffer[INET_ADDRSTRLEN];
                    if (inet_ntop(AF_INET, &(ipv4->sin_addr), buffer, INET_ADDRSTRLEN) != nullptr) {
                        ip = buffer;
                    }
                    break;
                }
            }
            freeifaddrs(addrs);
        } catch (...) {
            std::cerr << "Error occurred while retrieving the IP address" << std::endl;
        }

        return ip;
    }
//    inline std::string getIpAddressFromName(std::string name) {
//        char ip[INET_ADDRSTRLEN];
//        strcpy(ip, "0.0.0.0");
//        try{
//
//            struct ifaddrs *addrs, *tmp;
//            if (getifaddrs(&addrs) == -1) {
//                std::cout << "error get interface" << std::endl;
//
//                return "";
//            }
//
//            for (tmp = addrs; tmp != nullptr; tmp = tmp->ifa_next) {
//                if (tmp->ifa_addr == nullptr || tmp->ifa_addr->sa_family != AF_INET) continue;
//                if (strcmp(tmp->ifa_name, name.c_str()) == 0) {
//                    struct sockaddr_in *ipv4 = reinterpret_cast<struct sockaddr_in *>(tmp->ifa_addr);
//
//                    if (inet_ntop(AF_INET, &(ipv4->sin_addr), ip, INET_ADDRSTRLEN) == nullptr) {
//                        std::cout << " failed convert" << std::endl;
//                    }
//
//                    std::cout << " ip of eth : " << ip << std::endl;
//                    break;
//                }
//            }
//            freeifaddrs(addrs);
//        }catch (...){
////            ip= "unk";
//            std::cout << "error sock mac_ address" << std::endl;
//
//        }
//
//        return ip;
//    }

    inline int getMacAddress(char *mac_addr, const char *interface_name) {
        int sock;
        struct ifreq ifr;
        sock = socket(AF_INET, SOCK_DGRAM, 0);
        if (sock < 0) {
            std::cout << "error sock mac_ address" << std::endl;
            return -1;

        }
        strcpy(ifr.ifr_name, interface_name);
        if (ioctl(sock, SIOCGIFHWADDR, &ifr) < 0) {
            close(sock);
            return -1;
        }
        snprintf(mac_addr, 18, "%02X:%02X:%02X:%02X:%02X:%02X",
                 (unsigned char) ifr.ifr_hwaddr.sa_data[0],
                 (unsigned char) ifr.ifr_hwaddr.sa_data[1],
                 (unsigned char) ifr.ifr_hwaddr.sa_data[2],
                 (unsigned char) ifr.ifr_hwaddr.sa_data[3],
                 (unsigned char) ifr.ifr_hwaddr.sa_data[4],
                 (unsigned char) ifr.ifr_hwaddr.sa_data[5]);
        close(sock);

        return 0;
    }

//    inline std::string getMacAddress(const char *interface_name) {
//        char mac_addr[18];
//      try{
//
//          int sock;
//          struct ifreq ifr;
//          sock = socket(AF_INET, SOCK_DGRAM, 0);
//          if (sock < 0) {
//              std::cout << "error sock mac_ address" << std::endl;
//              return "";
//
//          }
//          strcpy(ifr.ifr_name, interface_name);
//          if (ioctl(sock, SIOCGIFHWADDR, &ifr) < 0) {
//              close(sock);
//              return "";
//          }
//          snprintf(mac_addr, 18, "%02X:%02X:%02X:%02X:%02X:%02X",
//                   (unsigned char) ifr.ifr_hwaddr.sa_data[0],
//                   (unsigned char) ifr.ifr_hwaddr.sa_data[1],
//                   (unsigned char) ifr.ifr_hwaddr.sa_data[2],
//                   (unsigned char) ifr.ifr_hwaddr.sa_data[3],
//                   (unsigned char) ifr.ifr_hwaddr.sa_data[4],
//                   (unsigned char) ifr.ifr_hwaddr.sa_data[5]);
//          close(sock);
//      }catch(...){
//          std::cout << "error catch sock mac_ address" << std::endl;
//
//      }
//        std::string res = std::string(mac_addr);
//        return res;
//    }

    inline std::string getMacAddress(const char *interface_name) {
        std::string mac_addr = "00:00:00:00:00:00"; // 默认MAC地址

        try {
            int sock = socket(AF_INET, SOCK_DGRAM, 0);
            if (sock < 0) {
                std::cerr << "Error creating socket" << std::endl;
                return mac_addr;
            }

            struct ifreq ifr;
            strcpy(ifr.ifr_name, interface_name);

            if (ioctl(sock, SIOCGIFHWADDR, &ifr) < 0) {
                std::cerr << "Error getting hardware address" << std::endl;
                close(sock);
                return mac_addr;
            }

            char mac_buffer[18];
            snprintf(mac_buffer, sizeof(mac_buffer), "%02X:%02X:%02X:%02X:%02X:%02X",
                     (unsigned char) ifr.ifr_hwaddr.sa_data[0],
                     (unsigned char) ifr.ifr_hwaddr.sa_data[1],
                     (unsigned char) ifr.ifr_hwaddr.sa_data[2],
                     (unsigned char) ifr.ifr_hwaddr.sa_data[3],
                     (unsigned char) ifr.ifr_hwaddr.sa_data[4],
                     (unsigned char) ifr.ifr_hwaddr.sa_data[5]);

            mac_addr = mac_buffer;

            close(sock);

        } catch (...) {
            std::cerr << "Exception occurred while retrieving MAC address" << std::endl;
        }

        return mac_addr;
    }
    inline std::string getInterfaceIpMacPair(std::unordered_set<std::string> adapter_list) {
        nlohmann::json data;
        for (auto u: adapter_list) {
            data[u]["ip_addr"] = getIpAddressFromName(u);
            data[u]["mac_addr"] = getMacAddress(u.c_str());
        }
        return data.dump();

    }
    inline std::string getInterfaceIpMacPair(std::vector<std::string> adapter_list) {
        nlohmann::json data;
        for (auto u: adapter_list) {
            data[u]["ip_addr"] = getIpAddressFromName(u);
            data[u]["mac_addr"] = getMacAddress(u.c_str());
        }
        return data.dump();

    }


    inline std::string exec_by_cpp(const std::string &command_src, std::shared_ptr<spdlog::logger> &logger, const std::string &arg = "") {
        // 验证和转义输入，防止命令注入
        if (command_src.find(";") != std::string::npos || command_src.find("`") != std::string::npos) {
            logger->warn("Invalid characters in command {}", command_src);
        }
        logger->info("exec bash command : {} : {}", command_src, arg);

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
            logger->error("Failed to execute command: {}, errno: {}", command, errno);
            return "";
        }

        char buffer[1024]; // 使用更大的缓冲区
        while (fgets(buffer, sizeof(buffer), pipe)) {
            result += buffer;
        }

        int returnCode = pclose(pipe);
        if (returnCode == -1) {
            logger->error("Error closing pipe for command: {}, errno: {}", command, errno);
        }
        return result;
    }
    inline std::string exec_by_cpp_only(const std::string &command_src,  const std::string &arg = "") {
        // 验证和转义输入，防止命令注入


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


        char buffer[1024]; // 使用更大的缓冲区
        while (fgets(buffer, sizeof(buffer), pipe)) {
            result += buffer;
        }

        int returnCode = pclose(pipe);

        return result;
    }
};

namespace bdw_http {

// **AgentStatus**
    struct AgentStatus {
        std::string name;
        int64_t cpu = 0;
        int64_t memory = 0;
        std::string status;
        std::string start_at;
        std::string detail;
        int64_t pid = 0;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentStatus, name, cpu, memory, status, start_at, detail, pid)
    };

// **BdwStatus**
    struct BdwStatus {
        std::vector<AgentStatus> status;
        std::string time;
        std::string uuid;
        std::string agent_guid;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(BdwStatus, status, time, uuid, agent_guid)
    };

// **BdwResp**
    struct BdwResp {
        std::string code;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(BdwResp, code)
    };

// **AgentDownloadRequest**
    struct AgentDownloadRequest {
        std::string agent_guid;
        std::string uuid;
        std::string ts;
        std::string target_path;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentDownloadRequest, agent_guid, uuid, ts, target_path)
    };

// **AgentDownloadResponse**
    struct AgentDownloadResponse {
        std::string agent_guid;
        uint32_t code;
        std::string uuid;
        int64_t ts;

        std::string bdw_name;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentDownloadResponse, agent_guid, code, uuid, ts, bdw_name)
    };

// **InvestigationCategory (枚举)**
    enum class InvestigationCategory {
        UnknownC = 0,
        NetLS = 1,
        ScheduleTaskLS = 2,
        ProcessDetail = 3,
        ProcessLS = 4,
        ServiceLS = 5,
        ServiceDetail = 6,
        CheckSupProcess = 7,
        CheckBracketedProcess = 8,
        CheckKernelModule = 9,
        CheckKernelSyms = 10,
        CheckBashrc = 11,
        RemoteClient = 12,
        AgentUpdate = 13,
        Udf = 14
    };

    inline std::string InvestigationCategoryToString(InvestigationCategory category) {
        switch (category) {
            case InvestigationCategory::UnknownC:
                return "UnknownC";
            case InvestigationCategory::NetLS:
                return "NetLS";
            case InvestigationCategory::ScheduleTaskLS:
                return "ScheduleTaskLS";
            case InvestigationCategory::ProcessDetail:
                return "ProcessDetail";
            case InvestigationCategory::ProcessLS:
                return "ProcessLS";
            case InvestigationCategory::ServiceLS:
                return "ServiceLS";
            case InvestigationCategory::ServiceDetail:
                return "ServiceDetail";
            case InvestigationCategory::CheckSupProcess:
                return "CheckSupProcess";
            case InvestigationCategory::CheckBracketedProcess:
                return "CheckBracketedProcess";
            case InvestigationCategory::CheckKernelModule:
                return "CheckKernelModule";
            case InvestigationCategory::CheckKernelSyms:
                return "CheckKernelSyms";
            case InvestigationCategory::CheckBashrc:
                return "CheckBashrc";
            case InvestigationCategory::RemoteClient:
                return "RemoteClient";
            case InvestigationCategory::AgentUpdate:
                return "AgentUpdate";
            case InvestigationCategory::Udf:
                return "Udf";
            default:
                return "Unknown";
        }
    }

// JSON 转换 InvestigationCategory（枚举）
    NLOHMANN_JSON_SERIALIZE_ENUM(InvestigationCategory, {
        { InvestigationCategory::UnknownC, "UnknownC" },
        { InvestigationCategory::NetLS, "NetLS" },
        { InvestigationCategory::ScheduleTaskLS, "ScheduleTaskLS" },
        { InvestigationCategory::ProcessDetail, "ProcessDetail" },
        { InvestigationCategory::ProcessLS, "ProcessLS" },
        { InvestigationCategory::ServiceLS, "ServiceLS" },
        { InvestigationCategory::ServiceDetail, "ServiceDetail" },
        { InvestigationCategory::CheckSupProcess, "CheckSupProcess" },
        { InvestigationCategory::CheckBracketedProcess, "CheckBracketedProcess" },
        { InvestigationCategory::CheckKernelModule, "CheckKernelModule" },
        { InvestigationCategory::CheckKernelSyms, "CheckKernelSyms" },
        { InvestigationCategory::CheckBashrc, "CheckBashrc" },
        { InvestigationCategory::RemoteClient, "RemoteClient" },
        { InvestigationCategory::AgentUpdate, "AgentUpdate" },
        { InvestigationCategory::Udf, "Udf" }
    })

// **InvCommand**
    struct InvCommand {
        InvestigationCategory category;
        std::string inv_uuid;
        std::string para;
        std::string command;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(InvCommand, category, inv_uuid, para, command)
    };

// **ClientInvFetchCommandReq**
    struct ClientInvFetchCommandReq {
        std::string agent_guid;
        std::string uuid;
        int64_t ts;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ClientInvFetchCommandReq, agent_guid, uuid, ts)
    };

// **ClientInvCommandResp**
    struct ClientInvCommandResp {
        std::string agent_guid;
        std::string uuid;
        std::string ts;
        std::vector<InvCommand> category;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ClientInvCommandResp, agent_guid, uuid, ts, category)
    };

// **ClientInvResultResp**
    struct ClientInvResultResp {
        std::string agent_guid;
        std::string inv_uuid;
        InvestigationCategory category;
        std::string result_raw;
        std::string alert_raw;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ClientInvResultResp, agent_guid, inv_uuid, category, result_raw, alert_raw)
    };

// **ServerResponse**
    struct ServerResponse {
        std::string agent_guid;
        std::string inv_uuid;
        int32_t code;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ServerResponse, agent_guid, inv_uuid, code)
    };

    struct AgentOnBoardRequest {
        std::string agent_guid;
        std::string agent_kernel_version;
        std::string agent_version;
        std::string agent_category;
        std::string adapter_info;
        std::string name;
        std::string ip_interface_mac_pair;
        std::string license_guid;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentOnBoardRequest, agent_guid, agent_kernel_version, agent_version,
                                       agent_category, adapter_info, name, ip_interface_mac_pair, license_guid)
    };

// **ClientStatus (枚举)**
    enum class ClientStatus {
        NewlyOnBoard = 0,
        Online = 1,
        UnValidLicense = 2,
        ErrorOnBoard = 3
    };

// JSON 转换 ClientStatus（枚举）
    NLOHMANN_JSON_SERIALIZE_ENUM(ClientStatus, {
        { ClientStatus::NewlyOnBoard, "NewlyOnBoard" },
        { ClientStatus::Online, "Online" },
        { ClientStatus::UnValidLicense, "UnValidLicense" },
        { ClientStatus::ErrorOnBoard, "ErrorOnBoard" }
    })

// **AgentOnBoardResponse**
    struct AgentOnBoardResponse {
        std::string agent_guid;
        ClientStatus status;
        int32_t code;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentOnBoardResponse, agent_guid, status, code)
    };

// **AgentRulesQueryRequest**
    struct AgentRulesQueryRequest {
        std::string query_guid;
        std::string agent_guid;
        std::string agent_version;
        std::string device_category;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentRulesQueryRequest, query_guid, agent_guid, agent_version, device_category)
    };

// **FileIOC**
    struct FileIOC {
        std::string file_name;
        std::string md5;
        std::string full_path;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(FileIOC, file_name, md5, full_path)
    };

// **NetIOC**
    struct NetIOC {
        std::vector<std::string> white_list_hs_rule;
        std::vector<std::string> black_list_hs_rule;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(NetIOC, white_list_hs_rule, black_list_hs_rule)
    };

// **AgentRulesQueryResponse**
    struct AgentRulesQueryResponse {
        std::string query_guid;
        std::string rule_version;
        int32_t code; // 1: net, 2: file, 3: both
        std::vector<FileIOC> file_ioc;
        NetIOC net_ioc;
        std::vector<std::string> command_ioc;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentRulesQueryResponse, query_guid, rule_version, code, file_ioc, net_ioc,
                                       command_ioc)
    };

    struct ScheduleTaskResponse {
        int32_t code;
        std::string uuid;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ScheduleTaskResponse, code, uuid)
    };

// **AdapterInfo**
    struct AdapterInfo {
        std::string name;
        uint64_t rx;
        uint64_t tx;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AdapterInfo, name, rx, tx)
    };

// **NetworkTrafficInfoResp**
    struct NetworkTrafficInfoResp {
        uint64_t ts;
        int32_t code = 0;
        std::string uuid;
        std::string agent_guid;
        std::vector<AdapterInfo> info;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(NetworkTrafficInfoResp, ts, code, uuid, agent_guid, info)
    };

// **NetworkListInfoReq**
    struct NetworkListInfoReq {
        std::string agent_guid;
        std::string uuid;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(NetworkListInfoReq, agent_guid, uuid)
    };

// **NetworkListInfo**
    struct NetworkListInfo {
        std::string proto;
        std::string local_addr;
        std::string remote_addr;
        int32_t local_port = 0;
        int32_t remote_port = 0;
        std::string state;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(NetworkListInfo, proto, local_addr, remote_addr, local_port, remote_port, state)
    };

// **NetworkListInfoResp**
    struct NetworkListInfoResp {
        NetworkListInfo info;
        int32_t code;
        std::string uuid;
        std::string agent_guid;
        std::vector<NetworkListInfo> net_list_info;
        std::optional<std::string> raw_info;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(NetworkListInfoResp, info, code, uuid, agent_guid, net_list_info, raw_info)
    };

// **ScheduleTaskListInfo**
    struct ScheduleTaskListInfo {
        std::string freq;
        std::string task;
        std::string account_name;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ScheduleTaskListInfo, freq, task, account_name)
    };

// **ScheduleTaskListInfoResp**
    struct ScheduleTaskListInfoResp {
        std::vector<ScheduleTaskListInfo> info;
        int32_t code;
        std::string uuid;
        std::string agent_guid;
        std::optional<std::string> raw_info;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ScheduleTaskListInfoResp, info, code, uuid, agent_guid, raw_info)
    };

// **ServiceInfo**
    struct ServiceInfo {
        std::string name;
        std::string command_line;
        std::string start_type;
        std::string service_type;
        std::string account_name;
        int32_t pid;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ServiceInfo, name, command_line, start_type, service_type, account_name, pid)
    };

// **ServiceListInfoResp**
    struct ServiceListInfoResp {
        std::vector<ServiceInfo> info;
        int32_t code;
        std::string uuid;
        std::string agent_guid;
        std::optional<std::string> raw_info;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ServiceListInfoResp, info, code, uuid, agent_guid, raw_info)
    };

// **ProcessInfo**
    struct ProcessInfo {
        int32_t process_id;
        std::string process_name;
        std::string command_line;
        std::string account_name;
        std::string image_file_name;
        std::string md5;
        std::string current_directory;
        int32_t p_process_id;
        std::string p_image_file_name;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ProcessInfo, process_id, process_name, command_line, account_name,
                                       image_file_name, md5, current_directory, p_process_id, p_image_file_name)
    };

// **ProcessInfoResp**
    struct ProcessInfoResp {
        ProcessInfo info;
        int32_t code;
        std::string uuid;
        std::string agent_guid;
        std::string raw_info;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ProcessInfoResp, info, code, uuid, agent_guid, raw_info)
    };

// **ProcessListInfoResp**
    struct ProcessListInfoResp {
        std::vector<ProcessInfoResp> info;
        int32_t code = 0;
        std::string uuid;
        std::string agent_guid;
        std::string raw_info;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(ProcessListInfoResp, info, code, uuid, agent_guid, raw_info)
    };

    enum class FileType {
        None = 0,
        Not_found = 1,
        Regular = 2,
        Directory = 3,
        Symlink = 4,
        Block = 5,
        Character = 6,
        Fifo = 7,
        Socket = 8,
        Unknown_f = 9
    };

    NLOHMANN_JSON_SERIALIZE_ENUM(FileType, {
        { FileType::None, "None" },
        { FileType::Not_found, "Not_found" },
        { FileType::Regular, "Regular" },
        { FileType::Directory, "Directory" },
        { FileType::Symlink, "Symlink" },
        { FileType::Block, "Block" },
        { FileType::Character, "Character" },
        { FileType::Fifo, "Fifo" },
        { FileType::Socket, "Socket" },
        { FileType::Unknown_f, "Unknown_f" }
    })

// **文件信息**
    struct FileInfo {
        std::string file_name;
        std::string file_path;
        //    std::optional<FileType> file_type;
        //    std::optional<std::string> mime_type;
        //    std::optional<uint32_t> size;
        std::string md5;
        //    std::optional<std::string> account_name;
        //    std::optional<std::string> group;
        //    std::optional<std::string> permissions;
        //    std::optional<uint64_t> create_timestamp;
        //    std::optional<uint64_t> modification_timestamp;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(FileInfo, file_name, file_path, md5)
    };

// **文件请求**
// struct FileInfoReq
//{
//    std::string agent_guid;
//    std::string file_name;
//    std::string uuid;
//
//    NLOHMANN_DEFINE_TYPE_INTRUSIVE(FileInfoReq, agent_guid, file_name, uuid)
//};

// **文件响应**
// struct FileInfoResp
//{
//    FileInfo info;
//    int32_t code;
//    std::string uuid;
//    std::string agent_guid;
//
//    NLOHMANN_DEFINE_TYPE_INTRUSIVE(FileInfoResp, info, code, uuid, agent_guid)
//};

// **文件字节**
// struct FileBytes
//{
//    std::string file_name;
//    std::string file_path;
//    std::vector<uint8_t> byte;
//
//    NLOHMANN_DEFINE_TYPE_INTRUSIVE(FileBytes, file_name, file_path, byte)
//};

// **文件字节响应**
// struct FileBytesResp
//{
//    FileBytes info;
//    int32_t code;
//    std::string uuid;
//    std::string agent_guid;
//
//    NLOHMANN_DEFINE_TYPE_INTRUSIVE(FileBytesResp, info, code, uuid, agent_guid)
//};

// **文件夹结构**
// struct FolderStructure
//{
//    std::string path;
//    FileType f_type;
//
//    NLOHMANN_DEFINE_TYPE_INTRUSIVE(FolderStructure, path, f_type)
//};

// **文件夹请求任务类型**
// enum class FolderInfoTask
//{
//    Detail = 0,
//    List = 1
//};
// NLOHMANN_JSON_SERIALIZE_ENUM(FolderInfoTask, {{FolderInfoTask::Detail, "Detail"},
//    {FolderInfoTask::List, "List"}})

// **文件夹信息请求**
    struct FolderInfoReq {
        std::string agent_guid;
        std::string file_name;
        std::string uuid;
        //    FolderInfoTask kind;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(FolderInfoReq, agent_guid, file_name, uuid)
    };

// **文件夹信息响应**
    struct FolderInfoResp {
        std::vector<FileInfo> info;
        //    std::vector<FolderStructure> stru;
        int32_t code;
        std::string uuid;
        std::string agent_guid;
        //    FolderInfoTask kind;
        std::string desc;
        std::string monitor_path;
        int64_t timestamp;
        std::string host_status;
        std::string base_host_id;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(FolderInfoResp, info, code, uuid, agent_guid, desc,
                                       monitor_path, timestamp, host_status, base_host_id)
    };

// **告警模板**
    enum class AlertTemplate {
        Unknown_t = 0,
        IOCsIPBlackList = 1,
        IOCsIPOutOfWhiteList = 2,
        IOCsFile = 3,
        IOCsPath = 4,
        IOCsCommand = 5,
        BehaviorTraffic = 6,
        Investigation = 7,
        FolderWatching = 8,
        RemoteResourceGet = 9
    };

    NLOHMANN_JSON_SERIALIZE_ENUM(AlertTemplate, {
        { AlertTemplate::Unknown_t, "Unknown_t" },
        { AlertTemplate::IOCsIPBlackList, "IOCsIPBlackList" },
        { AlertTemplate::IOCsIPOutOfWhiteList, "IOCsIPOutOfWhiteList" },
        { AlertTemplate::IOCsFile, "IOCsFile" },
        { AlertTemplate::IOCsPath, "IOCsPath" },
        { AlertTemplate::IOCsCommand, "IOCsCommand" },
        { AlertTemplate::BehaviorTraffic, "BehaviorTraffic" },
        { AlertTemplate::Investigation, "Investigation" },
        { AlertTemplate::FolderWatching, "FolderWatching" },
        { AlertTemplate::RemoteResourceGet, "RemoteResourceGet" }
    })

// **检测来源**
    enum class DetectionSource {
        Unknown_s = 0,
        RealTimeNetwork = 1,
        RealTimeCommand = 2,
        RealTimeFileWatching = 3,
        ScheduleFileCheck = 4,
        ScheduleFolderCheck = 5,
        Investigation_1 = 6
    };

    NLOHMANN_JSON_SERIALIZE_ENUM(DetectionSource, {
        { DetectionSource::Unknown_s, "Unknown_s" },
        { DetectionSource::RealTimeNetwork, "RealTimeNetwork" },
        { DetectionSource::RealTimeCommand, "RealTimeCommand" },
        { DetectionSource::RealTimeFileWatching, "RealTimeFileWatching" },
        { DetectionSource::ScheduleFileCheck, "ScheduleFileCheck" },
        { DetectionSource::ScheduleFolderCheck, "ScheduleFolderCheck" },
        { DetectionSource::Investigation_1, "Investigation_1" }
    })

// **告警报告**

// enum class AlertTemplate {
//     Unknown_t = 0, IOCsIPBlackList = 1, IOCsIPOutOfWhiteList = 2,
//     IOCsFile = 3, IOCsPath = 4, IOCsCommand = 5,
//     BehaviorTraffic = 6, Investigation = 7, FolderWatching = 8,
//     RemoteResourceGet = 25
// };

// enum class DetectionSource {
//     Unknown_s = 0, RealTimeNetwork = 1, RealTimeCommand = 2,
//     RealTimeFileWatching = 3, ScheduleFileCheck = 4,
//     ScheduleFolderCheck = 5, Investigation_1 = 6
// };

    struct AlertReport {
        std::string uuid;
        uint64_t timestamp;
        std::string agent_guid;
        std::optional<std::string> src_addr;
        std::optional<std::string> dst_addr;
        std::optional<uint32_t> src_port;
        std::optional<uint32_t> dst_port;
        std::optional<std::string> folder_path;
        std::optional<std::string> file_name;
        std::optional<std::string> md5;
        std::optional<uint32_t> protocol;
        std::optional<uint64_t> pid;
        std::string alert_level;
        AlertTemplate alert_template_category;
        DetectionSource detection_source;
        uint64_t ioc_rules_match{0};
        std::optional<std::string> process_name;
        std::optional<std::string> file_event;
        std::optional<std::string> rule_id;
    };

// **手动实现 JSON 转换**
    inline void to_json(nlohmann::json &j, const AlertReport &a) {
        j = nlohmann::json{
                {"uuid",                    a.uuid},
                {"timestamp",               a.timestamp},
                {"agent_guid",              a.agent_guid},
                {"alert_level",             a.alert_level},
                {"alert_template_category", a.alert_template_category},
                {"detection_source",        a.detection_source},
                {"ioc_rules_match",         a.ioc_rules_match}};
        if (a.src_addr)
            j["src_addr"] = *a.src_addr;
        if (a.dst_addr)
            j["dst_addr"] = *a.dst_addr;
        if (a.src_port)
            j["src_port"] = *a.src_port;
        if (a.dst_port)
            j["dst_port"] = *a.dst_port;
        if (a.folder_path)
            j["folder_path"] = *a.folder_path;
        if (a.file_name)
            j["file_name"] = *a.file_name;
        if (a.md5)
            j["md5"] = *a.md5;
        if (a.protocol)
            j["protocol"] = *a.protocol;
        if (a.pid)
            j["pid"] = *a.pid;
        if (a.process_name)
            j["process_name"] = *a.process_name;
        if (a.file_event)
            j["file_event"] = *a.file_event;
        if (a.rule_id)
            j["rule_id"] = *a.rule_id;
    }

    inline void from_json(const nlohmann::json &j, AlertReport &a) {
        j.at("uuid").get_to(a.uuid);
        j.at("timestamp").get_to(a.timestamp);
        j.at("agent_guid").get_to(a.agent_guid);
        j.at("alert_level").get_to(a.alert_level);
        j.at("alert_template_category").get_to(a.alert_template_category);
        j.at("detection_source").get_to(a.detection_source);
        j.at("ioc_rules_match").get_to(a.ioc_rules_match);

        if (j.contains("src_addr"))
            a.src_addr = j.at("src_addr").get<std::string>();
        if (j.contains("dst_addr"))
            a.dst_addr = j.at("dst_addr").get<std::string>();
        if (j.contains("src_port"))
            a.src_port = j.at("src_port").get<uint32_t>();
        if (j.contains("dst_port"))
            a.dst_port = j.at("dst_port").get<uint32_t>();
        if (j.contains("folder_path"))
            a.folder_path = j.at("folder_path").get<std::string>();
        if (j.contains("file_name"))
            a.file_name = j.at("file_name").get<std::string>();
        if (j.contains("md5"))
            a.md5 = j.at("md5").get<std::string>();
        if (j.contains("protocol"))
            a.protocol = j.at("protocol").get<uint32_t>();
        if (j.contains("pid"))
            a.pid = j.at("pid").get<uint64_t>();
        if (j.contains("process_name"))
            a.process_name = j.at("process_name").get<std::string>();
        if (j.contains("file_event"))
            a.file_event = j.at("file_event").get<std::string>();
    }

    struct AlertResponse {

        int32_t code;
        int32_t api;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(AlertResponse, code, api)
    };

    enum class SocketDetectIndex {
        SCI_UNK = 0,
        TcpInBlack = 1,
        TcpOutOfWhite = 2,
        UdpInBlack = 3,
        UdpOutOfWhite = 4,
        Normal = 5,
    };

    NLOHMANN_JSON_SERIALIZE_ENUM(SocketDetectIndex, {
        { SocketDetectIndex::SCI_UNK, "SCI_UNK" },
        { SocketDetectIndex::TcpInBlack, "TcpInBlack" },
        { SocketDetectIndex::TcpOutOfWhite, "TcpOutOfWhite" },
        { SocketDetectIndex::UdpInBlack, "UdpInBlack" },
        { SocketDetectIndex::UdpOutOfWhite, "UdpOutOfWhite" },
        { SocketDetectIndex::Normal, "Normal" }
    })

    struct SocketTuple {
        std::string src_ip;

        std::string dst_ip;
        uint32_t adapter;
        uint32_t src_port;
        uint32_t dst_port;
        uint64_t ts;
        uint16_t protocol;
        uint64_t pid;

        std::string p_name;
        std::string p_command;

        // Local queue metadata only. Never include this in the wire format.
        uint64_t capture_generation = 0;
        std::optional<uint32_t> syn_sequence;

        NLOHMANN_DEFINE_TYPE_INTRUSIVE(SocketTuple, dst_ip, adapter, src_port, dst_port, ts,
                                       protocol, pid, p_name, p_command)
    };
};
// #include <iostream>
// #include <vector>
// #include <nlohmann/json.hpp>

// using json = nlohmann::json;

// // **AgentStatus**
// struct AgentStatus {
//     std::string name;
//     int64_t cpu;
//     int64_t memory;
//     std::string status;
//     std::string start_at;
//     std::string detail;
//     int64_t pid;

//     NLOHMANN_DEFINE_TYPE_INTRUSIVE(AgentStatus, name, cpu, memory, status, start_at, detail, pid)
// };

// // **BdwStatus**
// struct BdwStatus {
//     std::vector<AgentStatus> status;
//     int64_t time;
//     std::string uuid;
//     std::string agent_guid;

//     NLOHMANN_DEFINE_TYPE_INTRUSIVE(BdwStatus, status, time, uuid, agent_guid)
// };
// using json = nlohmann::json;
// int main()
//{
//    // 创建 AlertReport 实例
//    AlertReport alert{
//            "12345-uuid",
//            1625140800,
//            "agent-001",
//            std::nullopt, // dst_addr 为 null
//            8080,
//            std::nullopt, // dst_port 为 null
//            "/path/to/folder",
//            "example.txt",
//            "abcd1234",
//            6,    // TCP
//            1234, // PID
//            "high",
//            AlertTemplate::IOCsIPBlackList,
//            DetectionSource::RealTimeNetwork,
//            5,            // ioc_rules_match
//            std::nullopt, // process_name 为 null
//            "file_event_example"};
//
//    // 序列化为 JSON
//    nlohmann::json j = alert;
//    std::cout << "Serialized JSON:\n"
//              << j.dump(4) << std::endl;
//
//    // 反序列化
//    AlertReport new_alert = j.get<AlertReport>();
//    std::cout << "Deserialized AlertReport:\n";
//    std::cout << "UUID: " << new_alert.uuid << std::endl;
//    std::cout << "Timestamp: " << new_alert.timestamp << std::endl;
//    std::cout << "Agent GUID: " << new_alert.agent_guid << std::endl;
//
//    return 0;
//}

//package mq;
//enum sock_detect_index{
//    SCI_UNK=0;
//    TcpInBlack = 1;
//    TcpOutOfWhite = 2;
//    UdpInBlack = 3;
//    UdpOutOfWhite = 4;
//    Normal=5;
//}
//        message socket_tuple{
//string src_ip = 1;
//string dst_ip = 2;
//uint32 adapter = 4;
//uint32 src_port = 5;
//uint32 dst_port = 6;
//optional uint32 size = 7;
//uint64 ts = 8;
//uint32 protocol = 9;
//optional uint64 pid = 10;
//optional string p_name = 11;
//optional string p_command = 12;
//
//}

//namespace command{
//    inline bool
//    fromBufferToSocketTupleOneAdapter(unsigned char *buffer, bdw_http::SocketTuple &st,
//                                      std::vector<std::string> &ip_addresses) {
//        struct iphdr *iph = (struct iphdr *) (buffer + sizeof(struct ethhdr));
//        struct sockaddr_in src, dst;
//
//        memset(&src, 0, sizeof(src));
//        memset(&dst, 0, sizeof(dst));
//
//        src.sin_addr.s_addr = iph->saddr;
//        dst.sin_addr.s_addr = iph->daddr;
//        st.src_ip = (inet_ntoa(src.sin_addr));
////    strncpy(st.src_ip, inet_ntoa(src.sin_addr), 16);
//        st.dst_ip = (inet_ntoa(dst.sin_addr));
//
////    strncpy(st.dst_ip, inet_ntoa(dst.sin_addr), 16);
//
//        bool is_init = false;
//        for (auto &ip: ip_addresses) {
//            if (std::strcmp(st.src_ip.c_str(), ip.c_str()) == 0) {
//                is_init = true;
//                break;
//            }
//        }
//        if (!is_init) {
//
//            return false;
//        }
//        unsigned short iphdrlen = 4 * (iph->ihl);
//
//        if (iph->protocol == 6) {
//
//            st.protocol = (6);
//
//            struct tcphdr *tcph = (struct tcphdr *) (buffer + sizeof(struct ethhdr) + iphdrlen);
//            st.src_port = (ntohs(tcph->source));
//            st.dst_port = (ntohs(tcph->dest));
//            // st.src_ip = inet_ntoa(src.sin_addr);
//            return true;
//        } else if (iph->protocol == 17) {
//
//            st.protocol = (17);
//            struct udphdr *udph = (struct udphdr *) (buffer + sizeof(struct ethhdr) + iphdrlen);
//            st.src_port = (ntohs(udph->source));
//            st.dst_port = (ntohs(udph->dest));
//            return true;
//
//        } else {
//            return false;
//
//        }
//    }
//    inline bool getIpAddressFromName(std::string name, std::vector<std::string> &ip_address) {
//        char ip[INET_ADDRSTRLEN];
//        struct ifaddrs *addrs, *tmp;
//
//        if (getifaddrs(&addrs) == -1) {
//
//            exit(1);
//            return false;
//        }
//        for (tmp = addrs; tmp != nullptr; tmp = tmp->ifa_next) {
//
//            if (tmp->ifa_addr == nullptr || tmp->ifa_addr->sa_family != AF_INET) continue;
//            if (strcmp(tmp->ifa_name, name.c_str()) == 0) {
//                struct sockaddr_in *ipv4 = reinterpret_cast<struct sockaddr_in *>(tmp->ifa_addr);
//
//                if (inet_ntop(AF_INET, &(ipv4->sin_addr), ip, INET_ADDRSTRLEN) == nullptr) {
//                    std::cout << " failed convert" << std::endl;
//                }else{
//
//                    ip_address.push_back(ip);
//                }
//
////            break;
//            }
//        }
//        freeifaddrs(addrs);
//        return !ip_address.empty();
//    }
//    inline std::string getIpAddressFromName(std::string name) {
//        char ip[INET_ADDRSTRLEN];
//        struct ifaddrs *addrs, *tmp;
//        if (getifaddrs(&addrs) == -1) {
//            std::cout << "error get interface" << std::endl;
//
//            return "";
//        }
//
//        for (tmp = addrs; tmp != nullptr; tmp = tmp->ifa_next) {
//            if (tmp->ifa_addr == nullptr || tmp->ifa_addr->sa_family != AF_INET) continue;
//            if (strcmp(tmp->ifa_name, name.c_str()) == 0) {
//                struct sockaddr_in *ipv4 = reinterpret_cast<struct sockaddr_in *>(tmp->ifa_addr);
//
//                if (inet_ntop(AF_INET, &(ipv4->sin_addr), ip, INET_ADDRSTRLEN) == nullptr) {
//                    std::cout << " failed convert" << std::endl;
//                }
//
//                std::cout << " ip of eth : " << ip << std::endl;
//                break;
//            }
//        }
//        freeifaddrs(addrs);
//
//        return ip;
//    }
//    inline int getMacAddress(char*mac_addr, const char* interface_name){
//        int sock;
//        struct ifreq ifr;
//        sock = socket(AF_INET, SOCK_DGRAM, 0);
//        if(sock<0){
//            std::cout<<"error sock mac_ address"<<std::endl;
//            return -1;
//
//        }
//        strcpy(ifr.ifr_name, interface_name);
//        if(ioctl(sock, SIOCGIFHWADDR, &ifr)<0){
//            close(sock);
//            return -1;
//        }
//        snprintf(mac_addr, 18, "%02X:%02X:%02X:%02X:%02X:%02X",
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[0],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[1],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[2],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[3],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[4],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[5]);
//        close(sock);
//
//        return 0;
//    }
//    inline std::string getMacAddress( const char* interface_name){
//        char mac_addr[18];
//        int sock;
//        struct ifreq ifr;
//        sock = socket(AF_INET, SOCK_DGRAM, 0);
//        if(sock<0){
//            std::cout<<"error sock mac_ address"<<std::endl;
//            return "";
//
//        }
//        strcpy(ifr.ifr_name, interface_name);
//        if(ioctl(sock, SIOCGIFHWADDR, &ifr)<0){
//            close(sock);
//            return "";
//        }
//        snprintf(mac_addr, 18, "%02X:%02X:%02X:%02X:%02X:%02X",
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[0],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[1],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[2],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[3],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[4],
//                 (unsigned char)ifr.ifr_hwaddr.sa_data[5]);
//        close(sock);
//        std::string res = std::string (mac_addr);
//        return res;
//    }
//    inline std::string getInterfaceIpMacPair(std::vector<std::string> adapter_list){
//        nlohmann::json  data;
//        for(auto u: adapter_list){
//            data[u]["ip_addr"] = getIpAddressFromName(u);
//            data[u]["mac_addr"] = getMacAddress(u.c_str());
//        }
//        return data.dump();
//
//    }
//
//    inline std::string exec_by_cpp(const std::string& command_src, std::shared_ptr<spdlog::logger> &logger ,const std::string& arg = "") {
//        std::ostringstream result;
//
//        // 防止命令注入，使用 boost::process 执行命令
//        namespace bp = boost::process;
//        bp::ipstream pipe_stream;
//
//        if (command_src.find("%s") != std::string::npos) {
//            auto command_format = boost::format(command_src);
//            std::string formatted_command = (command_format % arg).str();
//            try {
//                bp::child c(formatted_command, bp::std_out > pipe_stream);
//                c.wait();
//            } catch (const std::exception& e) {
//                logger->error("Error executing command: {}", e.what());
//                return "";
//            }
//        } else {
//            try {
//                bp::child c(command_src, bp::std_out > pipe_stream);
//                c.wait();
//            } catch (const std::exception& e) {
//                logger->error("Error executing command: {}", e.what());
//                return "";
//            }
//        }
//
//        // 从流中读取结果
//        std::string line;
//        while (std::getline(pipe_stream, line)) {
//            result << line << "\n";
//        }
//
//        return result.str();
//    }
//};
#endif // BDW_CLE_HTTP_STRU_H
