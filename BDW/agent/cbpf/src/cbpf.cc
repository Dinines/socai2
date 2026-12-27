//
// Created by lychee on 25-3-11.
//

#include <linux/tcp.h>   // 包含 ETH_P_ALL 和 struct ethhdr
#include <linux/udp.h>   // 包含 ETH_P_ALL 和 struct ethhdr

#include <ifaddrs.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <cstring>
#include <chrono>
#include <cstddef>

#include <sys/socket.h>
#include <net/if.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <iostream>
#include <cstdio> // snprintf
#include "spdlog/sinks/rotating_file_sink.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "spdlog/spdlog.h"

#include "cbpf.h"
#include "bdw_packet_filter.h"
#include "classic.h"
#include "outbound.h"
#include "stop_wait.h"

#include "../../sys/collector_loggers.h"

inline bool
fromBufferToSocketTupleOneAdapter(const unsigned char *buffer, std::size_t size,
                                  bdw_http::SocketTuple &st,
                                  const std::vector<std::string> &ip_addresses,
                                  bdw::packet::OutboundFlows &flows, bool outgoing) {
    bdw::packet::Tuple tuple;
    if (!bdw::packet::decode_frame(buffer, size, tuple) ||
        !flows.accept(tuple, ip_addresses, outgoing, std::chrono::steady_clock::now())) return false;
    st.src_ip = tuple.src_ip;
    st.dst_ip = tuple.dst_ip;
    st.protocol = tuple.protocol;
    st.src_port = tuple.src_port;
    st.dst_port = tuple.dst_port;
    st.syn_sequence = tuple.syn_sequence;
    return true;
}

struct sock_filter tcp_bpfcode[] = {

        BPF_STMT(BPF_LD + BPF_H + BPF_ABS, 12),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x800, 0, 8),
        /* check if ip protocol field is tcp */
        BPF_STMT(BPF_LD + BPF_B + BPF_ABS,),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x6, 0, 6),
        /* check if fragment offset is 0 */
        BPF_STMT(BPF_LD + BPF_H + BPF_ABS, 20),
        BPF_JUMP(BPF_JMP + BPF_JSET + BPF_K, 0x1fff, 4, 0),
        /* load ip header length in the index register */
        BPF_STMT(BPF_LDX + BPF_B + BPF_MSH, 14),
        /* check if tcp syn flag is set */
        BPF_STMT(BPF_LD + BPF_B + BPF_IND, 27),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x2, 0, 1),
        /* return the entire packet */
        BPF_STMT(BPF_RET + BPF_K, 0x40000),
        /* discard the packet */
        BPF_STMT(BPF_RET + BPF_K, 0),
};

cbpf_collect::cbpf_collect(const std::string &ifname) {
    this->ifname = ifname;
}

void cbpf_collect::listeh_cbpf(threadsafe_queue<bdw_http::SocketTuple> &socket_queue) {
    listeh_cbpf_until_stopped(socket_queue, -1);
}

void cbpf_collect::listeh_cbpf_until_stopped(threadsafe_queue<bdw_http::SocketTuple> &socket_queue, int stop_fd,
                                             uint64_t generation, unsigned idle_sec) {
    // The interface can disappear between scheduling and worker startup.
    if (ifname.empty()) return;
    const auto interface_index = if_nametoindex(ifname.c_str());
    if (interface_index == 0) return;

//    cbpf_collect_logger->flush_on(spdlog::level::info);
    unsigned char buffer[ETH_HLEN + UINT16_MAX];  // Ethernet header plus a complete IPv4 datagram
    memset(buffer, 0, sizeof(buffer));
    std::vector<std::string> ip_address;
    cbpf_collect_logger->info(" listeh_cbpf {}", ifname);
    auto res = common_func::getIpAddressFromName(ifname, ip_address);
    cbpf_collect_logger->info(" listeh_cbpf  res {},  {}, {}", res, ip_address.size(), ifname);

    if (!res) {
        cbpf_collect_logger->error("cannot locate specified interface name {}. exit. {} ", ifname, errno);
//        exit(-1);
        return;
    }
    for (auto u: ip_address) {

        cbpf_collect_logger->info(" fetching interface's ip addr {} ", u);
    }
    // Protocol zero prevents delivery until both filtering and binding succeed.
    int sfd = socket(AF_PACKET, SOCK_RAW, 0);
    if (sfd < 0) {
        cbpf_collect_logger->error("socket error socket(AF_PACKET, SOCK_RAW, 0) {} . exit {}. ",
                                   __LINE__,
                                   errno);
        return;
//        exit(EXIT_FAILURE);
    }

    struct SocketGuard {
        int fd;
        ~SocketGuard() { close(fd); }
    } socket_guard{sfd};

    const auto filter = bdw::packet::attach_filter(sfd, bdw::packet::classic_filter());
    if (filter.backend == bdw::packet::Backend::failed) {
        cbpf_collect_logger->error("packet filter failed: ebpf={} classic={}",
                                   filter.ebpf_error, filter.classic_error);
        return;
    }
    if (filter.backend == bdw::packet::Backend::classic)
        cbpf_collect_logger->info("packet filter classic, ebpf errno={}", filter.ebpf_error);
    else
        cbpf_collect_logger->info("packet filter ebpf");

    struct sockaddr_ll addr;
    memset(&addr, 0, sizeof(addr));
    addr.sll_family = AF_PACKET;
    addr.sll_protocol = htons(ETH_P_ALL);
    addr.sll_ifindex = interface_index;

    if (bind(sfd, (struct sockaddr *) &addr, sizeof(addr)) == -1) {
//        perror("bind");
        cbpf_collect_logger->error("bind error  {} . exit. errno:{} ", __LINE__, errno);
        return;
        exit(EXIT_FAILURE);
    }
    // The filter is attached and the receive socket is bound to this interface.
    if (startup_) startup_->initialized();
    bdw::packet::OutboundFlows flows(idle_sec);
    // create a named pipe
//    FifoClientForWrite pmsg{CBPF_FIFO};

    // receive some packets
    const int receive_flags = stop_fd >= 0 ? MSG_DONTWAIT : 0;
    int packet_count = 0;
    cbpf_collect_logger->warn("last step for entering loop ");
    while (true) {
        if (stop_fd >= 0 && !bdw_runtime::wait_readable(sfd, stop_fd)) {
            return;
        }
        socklen_t saddr_len = sizeof(addr);
        const auto r = recvfrom(sfd, buffer, sizeof(buffer), receive_flags,
                                (struct sockaddr *) &addr, &saddr_len);
        if (r < 0) {
            if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) {
                continue;
            }
            cbpf_collect_logger->error("recvfrom error  {}  {}, errno: {}. exit. ", __LINE__, r, errno);
            return;
        }
        if (saddr_len < offsetof(sockaddr_ll, sll_pkttype) + sizeof(addr.sll_pkttype) ||
            addr.sll_ifindex != static_cast<int>(interface_index) ||
            (addr.sll_pkttype != PACKET_OUTGOING && addr.sll_pkttype != PACKET_HOST)) continue;
        bdw_http::SocketTuple socket_data{};
        socket_data.adapter = interface_index;
        socket_data.pid = 0;
        socket_data.capture_generation = generation;

        auto res1 = fromBufferToSocketTupleOneAdapter(buffer, static_cast<std::size_t>(r),
                                                     socket_data, ip_address, flows,
                                                     addr.sll_pkttype == PACKET_OUTGOING);
        if (res1) {

            socket_data.ts = (common_func::now());
//            socket_data.is_filter =1;
            bool res2 = socket_queue.push_m(socket_data);
//            nlohmann::json j = socket_data;
//            std::string json_string = j.dump(4);
//            std::cout<< "cbpf "<<json_string<<std::endl;
            if (packet_count % 1000 == 0) {
                nlohmann::json j = socket_data;
                std::string json_string = j.dump(4);
                cbpf_collect_logger->warn("cbpf  statistic count {}, curr: {}", packet_count, json_string);
            }
            if (!res2) {
//                from_pb_to_json_string(socket_data, error_send);
                nlohmann::json j = socket_data;
                std::string json_string = j.dump(4);
                cbpf_collect_logger->error("error send cbpf {}", json_string);
            }
        }
        packet_count++;
//        if(packet_count==10) break;
        //   if (!(socket_data.protocol == 17 &&
        //         std::strcmp(socket_data.src_ip, ip_address.c_str()) != 0)) {
        //     // send to namedpipe ./net_socket

        //   }
    }
}
