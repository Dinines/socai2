// Isolated /check/test --cost only. Run as PID 1 with --network none and a
// private writable /tmp. No host mounts, external traffic or packet fixtures.
#include "cbpf.h"
#include "collector_loggers.h"
#include "net_detect.h"
#include <sys/eventfd.h>
#include <sys/stat.h>
#include <unistd.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <thread>

namespace {
using namespace net_hs_scanner;
using bdw::owner::Status;
using bdw_http::SocketTuple;
using Kind = bdw_http::SocketDetectIndex;
int output = STDOUT_FILENO;
[[noreturn]] void fail_line(int line) {
    dprintf(output, "%d\n", line);
    std::_Exit(1);
}
#define CHECK(expr) do { if (!(expr)) fail_line(__LINE__); } while (false)

// Only the measuring thread invokes PacketFilter, after capture has stopped.
unsigned calls = 0;
Status counted_udp(const std::string &src, uint32_t sport, const std::string &dst,
                   uint32_t dport, uint16_t proto, uint64_t &pid, char (&text)[256]) {
    CHECK(proto == IPPROTO_UDP);
    ++calls;
    return bdw::owner::lookup(src, sport, dst, dport, proto, pid, text);
}
Status counted_syn(const std::string &src, uint32_t sport, const std::string &dst,
                   uint32_t dport, uint32_t seq, uint64_t &pid, char (&text)[256]) {
    ++calls;
    return bdw::owner::lookup_syn(src, sport, dst, dport, seq, pid, text);
}
int no_fallback(const SocketTuple &, char (&)[256]) { fail_line(__LINE__); }

struct Scenario {
    const char *tcp, *udp, *white, *black;
    Kind tcp_result, udp_result;
    bool wildcard;
};
constexpr Scenario cases[] = {
    {"tcp_wildcard", "udp_wildcard", "w,127.0.0.2:*_*", nullptr, Kind::Normal, Kind::Normal, true},
    {"tcp_name", "udp_name", "w,127.0.0.2:*_test", nullptr, Kind::Normal, Kind::Normal, false},
    {"tcp_overlap", "udp_overlap", "w,127.0.0.2:*_*", "b,127.0.0.2:*_/check/test*",
     Kind::TcpInBlack, Kind::UdpInBlack, false},
    {"tcp_outside", "udp_outside", "w,127.0.0.3:*_*", nullptr,
     Kind::TcpOutOfWhite, Kind::UdpOutOfWhite, false},
};

void load_case(const Scenario &s) {
    nlohmann::json config = R"({
        "if_name":"lo", "bpf_on":"on", "netstat_bash_on":"on",
        "net_ioc":{"black_list_hs_rule":[], "white_list_hs_rule":[]},
        "file_ioc":[], "command_ioc":[],
        "static_config":{"file_check_list":[],"file_watch_list":[],"file_ioc_detection":0}
    })"_json;
    auto &network = config["net_ioc"];
    network["white_list_hs_rule"].push_back(s.white);
    if (s.black) network["black_list_hs_rule"].push_back(s.black);
    std::ofstream rules("rules.json");
    rules << config;
    rules.close();
    CHECK(rules.good() && re2match::instance().reload_rules("rules.json"));
}

void measure(PacketFilter &filter, const SocketTuple &packet, const Scenario &s) {
    const bool tcp = packet.protocol == IPPROTO_TCP;
    const auto expected = tcp ? s.tcp_result : s.udp_result;
    const auto pid = static_cast<uint64_t>(getpid());
    const auto run = [&] {
        auto before = calls;
        PacketFilter::Pending item{};
        item.packet = std::make_shared<SocketTuple>(packet);
        filter.prepare(item, 0);
        auto rules = re2match::instance().snapshot();
        CHECK(filter.detect_packet(item.packet, 0, rules->netstat_bash_on, *rules, &item) == expected);
        if (calls == before) {
            CHECK(s.wildcard && !item.packet->pid && item.packet->p_name == "unk");
        } else {
            CHECK(calls == before + 1 && item.packet->pid == pid);
            CHECK(item.packet->p_name.find("/check/test ") == 0);
        }
    };
    constexpr unsigned iterations = 32;
    for (int i = 0; i < 3; ++i) run();
    calls = 0;
    const auto start = std::chrono::steady_clock::now();
    for (unsigned i = 0; i < iterations; ++i) run();
    const auto elapsed = std::chrono::steady_clock::now() - start;
    auto us = std::chrono::duration_cast<std::chrono::microseconds>(elapsed).count();
    dprintf(output, "COST %s %u %lld %u\n", tcp ? s.tcp : s.udp, calls,
            static_cast<long long>(us), iterations);
}

sockaddr_in endpoint(int fd) {
    sockaddr_in address{};
    socklen_t len = sizeof(address);
    CHECK(!getsockname(fd, reinterpret_cast<sockaddr *>(&address), &len));
    CHECK(address.sin_addr.s_addr == htonl(INADDR_LOOPBACK) && address.sin_port);
    return address;
}
} // namespace

int main(int argc, char **argv) try {
    CHECK(getpid() == 1 && argc == 2 && std::string(argv[1]) == "--cost");
    const int result = dup(STDOUT_FILENO);
    CHECK(result >= 0);
    output = result;
    CHECK(std::freopen("/dev/null", "w", stdout) && std::freopen("/dev/null", "w", stderr));
    char dir[] = "/tmp/owner-cost-XXXXXX";
    CHECK(mkdtemp(dir) && !chdir(dir) && !mkdir("logs", 0700));
    alarm(30);
    const auto index = if_nametoindex("lo");
    CHECK(index);
    const Interfaces interfaces{{index, "lo"}};
    PacketFilter filter(counted_udp, bdw::owner::stop, if_nametoindex, no_fallback, counted_syn);
    load_case(cases[0]);
    const auto generation = filter.begin_capture(interfaces, true);
    int server = socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in local{};
    local.sin_family = AF_INET;
    local.sin_addr.s_addr = htonl(INADDR_LOOPBACK + 1);
    auto address = reinterpret_cast<sockaddr *>(&local);
    CHECK(server >= 0 && !bind(server, address, sizeof(local)) && !listen(server, 1));
    socklen_t local_size = sizeof(local);
    CHECK(!getsockname(server, address, &local_size) && local.sin_port);
    threadsafe_queue<SocketTuple> packets("input");
    int stop = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
    CHECK(stop >= 0);
    std::thread receiver([&] {
        cbpf_collect("lo").listeh_cbpf_until_stopped(packets, stop, generation);
    });
    usleep(500000);
    int client = socket(AF_INET, SOCK_STREAM, 0);
    CHECK(client >= 0 && !connect(client, address, sizeof(local)));
    int session = accept(server, nullptr, nullptr);
    CHECK(session >= 0);
    for (int i = 0; i < 300 && packets.empty(); ++i) usleep(10000);
    CHECK(!eventfd_write(stop, 1));
    receiver.join();
    close(stop);
    packets.close();
    auto tcp = packets.wait_and_pop();
    CHECK(tcp && tcp->syn_sequence && tcp->protocol == IPPROTO_TCP && tcp->adapter == index);
    CHECK(tcp->capture_generation == generation && tcp->src_ip == "127.0.0.1" && tcp->dst_ip == "127.0.0.2");
    CHECK(tcp->src_port == ntohs(endpoint(client).sin_port) && tcp->dst_port == ntohs(local.sin_port));

    // UDP connect establishes a real socket tuple without sending a payload.
    int datagram = socket(AF_INET, SOCK_DGRAM, 0);
    CHECK(datagram >= 0 && !connect(datagram, address, sizeof(local)));
    SocketTuple udp{};
    udp.src_ip = "127.0.0.1";
    udp.dst_ip = "127.0.0.2";
    udp.src_port = ntohs(endpoint(datagram).sin_port);
    udp.dst_port = ntohs(local.sin_port);
    udp.protocol = IPPROTO_UDP;
    udp.adapter = index;
    udp.capture_generation = generation;
    net_scan_logger->set_level(spdlog::level::off);
    for (const auto &s : cases) {
        load_case(s);
        measure(filter, *tcp, s);
        measure(filter, udp, s);
    }
    filter.end_capture();
    close(datagram);
    close(session);
    close(client);
    close(server);
    return 0;
} catch (...) {
    fail_line(__LINE__);
}
