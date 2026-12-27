//
// Created by lychee on 25-3-11.
//

#ifndef BDW_HTTP_CBPF_H
#define BDW_HTTP_CBPF_H
#include <linux/if_ether.h>   // 包含 ETH_P_ALL 和 struct ethhdr
#include <linux/if_packet.h>   // 包含 ETH_P_ALL 和 struct ethhdr

#include <linux/ip.h>         // 包含 struct iphdr
//#include <netpacket/packet.h> // 包含 struct sockaddr_ll
#include <sys/socket.h>       // 包含 socket 相关定义
#include <netinet/in.h>       // 包含 struct sockaddr_in
#include <arpa/inet.h>        // 包含 htons 等网络字节序相关函数
#include <string.h>
#include <linux/filter.h> //sock_filter sock_fprog
#include <stdio.h>
#include <stdlib.h>
#include <net/if.h> // 用于 if_nametoindexclear
#include <unistd.h> // 用于 close
#include <ifaddrs.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <cstring>

#include <sys/socket.h>
#include <net/if.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <iostream>
#include <cstdio> // snprintf
#ifndef INCLUDE_NLOHMANN_JSON_HPP_
#include "nlohmann/json.hpp"
#endif
#include "http_stru.h"
#include "thread_queue.h"
#include "../../sys/collector_startup.h"
#include "../../config/network_defaults.h"

//bool getIpAddressFromName(std::string name, std::vector<std::string> &ip_address);
//std::string getIpAddressFromName(std::string name);
//int getMacAddress(char*mac_addr, const char* interface_name);
//
//std::string getMacAddress( const char* interface_name);
//std::string getInterfaceIpMacPair(std::vector<std::string> adapter_list);
class cbpf_collect{
private:
    std::string ifname;
    bdw_runtime::CollectorStartup::Check *startup_ = nullptr;

public:
    cbpf_collect(const std::string &ifname);
    cbpf_collect(const std::string &name, bdw_runtime::CollectorStartup::Check *startup)
        : cbpf_collect(name) { startup_ = startup; }

//    template<class T>
    void listeh_cbpf(threadsafe_queue<bdw_http::SocketTuple> &socket_queue);
    void listeh_cbpf_until_stopped(threadsafe_queue<bdw_http::SocketTuple> &socket_queue, int stop_fd,
                                   uint64_t generation = 0,
                                   unsigned idle_sec = bdw_config::outbound_idle_sec);
};
#endif //BDW_HTTP_CBPF_H
