// Explicitly isolated kernel check. Only run as PID 1 with loopback and
// private PID/network namespaces. No external network or host mounts.
#include "cbpf.h"
#include "collector_loggers.h"
#include "net_detect.h"
#include <sys/eventfd.h>
#include <sys/wait.h>
#include <sys/stat.h>
#include <atomic>
#include <iostream>

#define CHECK(x) do { if (!(x)) { std::cerr << "check failed line " << __LINE__ << '\n'; std::_Exit(1); } } while (0)

using namespace net_hs_scanner;
using bdw_http::SocketTuple;
using bdw::owner::Status;
using Kind = bdw_http::SocketDetectIndex;
using Pending = PacketFilter::Pending;

std::atomic<int> calls{0}, legacy_calls{0};
Status check_syn(const std::string &src, uint32_t sport, const std::string &dst,
                 uint32_t dport, uint32_t seq, uint64_t &pid, char (&text)[256]) {
    ++calls;
    return bdw::owner::lookup_syn(src, sport, dst, dport, seq, pid, text);
}
int fallback(const SocketTuple &, char (&text)[256]) {
    ++legacy_calls;
    std::strcpy(text, "/check/test");
    return getpid();
}

void reload(bool capture = true, bool process = true, bool block = false) {
    nlohmann::json config = R"({
        "if_name":"lo", "bpf_on":"on", "netstat_bash_on":"on",
        "net_ioc":{"black_list_hs_rule":[], "white_list_hs_rule":["w,127.0.0.2:*_test"]},
        "file_ioc":[], "command_ioc":[],
        "static_config":{"file_check_list":[],"file_watch_list":[],"file_ioc_detection":0}
    })"_json;
    if (!capture) config["bpf_on"] = "off";
    if (!process) config["netstat_bash_on"] = "off";
    if (block) config["net_ioc"]["black_list_hs_rule"] = {"b,127.0.0.2:*_/check/test*"};
    std::ofstream("rules.json") << config;
    CHECK(re2match::instance().reload_rules("rules.json"));
}

int main(int argc, char **argv) {
    if (getpid() != 1 || argc != 2) return 77;
    bool kernel = std::string(argv[1]) == "--kernel";
    if (!kernel && std::string(argv[1]) != "--fallback") return 77;
    mkdir("logs", 0700);
    alarm(25);
    const auto index = if_nametoindex("lo");
    CHECK(index);
    const Interfaces interfaces{{index, "lo"}};
    int server = socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in local{};
    local.sin_family = AF_INET;
    local.sin_addr.s_addr = htonl(INADDR_LOOPBACK + 1);
    socklen_t len = sizeof(local);
    CHECK(server >= 0 && !bind(server, (sockaddr *)&local, len));
    CHECK(!getsockname(server, (sockaddr *)&local, &len) && !listen(server, 2));
    int control[2];
    CHECK(!pipe(control));
    const auto child = fork();
    CHECK(child >= 0);
    if (!child) {
        close(server);
        close(control[1]);
        char signal;
        int client = socket(AF_INET, SOCK_STREAM, 0);
        CHECK(client >= 0 && read(control[0], &signal, 1) == 1);
        CHECK(!connect(client, (sockaddr *)&local, len));
        CHECK(read(control[0], &signal, 1) == 1 && write(client, "ping", 4) == 4);
        CHECK(read(control[0], &signal, 1) == 1);
        // Free the endpoint immediately, then let a different process reuse it.
        linger reset{1, 0};
        CHECK(!setsockopt(client, SOL_SOCKET, SO_LINGER, &reset, sizeof(reset)));
        close(client);
        _exit(0);
    }
    close(control[0]);
    PacketFilter filter(bdw::owner::lookup, bdw::owner::stop, if_nametoindex, fallback, check_syn);
    reload();
    auto generation = filter.begin_capture(interfaces, true);
    threadsafe_queue<SocketTuple> input("input");
    int stop = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
    CHECK(stop >= 0);
    std::thread receiver([&] {
        cbpf_collect("lo").listeh_cbpf_until_stopped(input, stop, generation);
    });
    usleep(500000);
    CHECK(write(control[1], "c", 1) == 1);
    int session = accept(server, nullptr, nullptr);
    CHECK(session >= 0);
    for (int i = 0; i < 300 && input.empty(); ++i) usleep(10000);
    CHECK(!eventfd_write(stop, 1));
    receiver.join();
    cbpf_collect_logger->flush();
    std::ifstream trace("logs/cbpf_collect_logger.log");
    std::string line;
    bool attached = false;
    const auto expected = kernel ? "packet filter ebpf" : "packet filter classic,";
    while (std::getline(trace, line)) if (line.find(expected) != std::string::npos) attached = true;
    CHECK(attached);
    close(stop);
    input.close();
    auto original = input.wait_and_pop();
    CHECK(original && original->syn_sequence && original->adapter == index && original->protocol == 6);
    const nlohmann::json json = *original;
    CHECK(!json.contains("syn_sequence") && !json.contains("capture_generation"));
    auto prepare = [&](SocketTuple packet, int backlog = 0) {
        Pending item{};
        item.packet = std::make_shared<SocketTuple>(std::move(packet));
        filter.prepare(item, backlog);
        return item;
    };
    auto detect = [&](Pending &item, int backlog = 0, bool enabled = true) {
        return filter.detect_packet(item.packet, backlog, enabled, *re2match::instance().snapshot(), &item);
    };
    auto unknown = [&](Pending &item) {
        CHECK(detect(item) == Kind::TcpOutOfWhite && !item.packet->pid && item.packet->p_name == "unk");
    };
    auto held = prepare(*original);
    if (!kernel) {
        CHECK(held.status == Status::unavailable);
        unknown(held);
        CHECK(calls == 1 && legacy_calls == 0);
    } else {
        CHECK(held.status == Status::found && held.pid == static_cast<uint64_t>(child));
        CHECK(detect(held) == Kind::Normal && held.packet->pid == held.pid);
    }
    CHECK(write(control[1], "d", 1) == 1);
    char data[4];
    CHECK(recv(session, data, sizeof(data), MSG_WAITALL) == 4);
    usleep(100000);
    if (kernel) {
        auto active = prepare(*original);
        CHECK(active.status == Status::found && active.pid == held.pid && detect(active) == Kind::Normal);
        auto wrong = *original;
        ++*wrong.syn_sequence;
        auto rebound = prepare(wrong);
        CHECK(rebound.status == Status::unknown);
        unknown(rebound);
        CHECK(legacy_calls == 0);
    }
    auto before = calls.load();
    auto skipped = prepare(*original, 21);
    unknown(skipped);
    reload(false);
    auto off = prepare(*original);
    unknown(off);
    reload(true, false);
    auto disabled = prepare(*original);
    unknown(disabled);
    reload();
    unknown(held);
    CHECK(calls == before);
    reload(true, true, true);
    if (kernel) {
        threadsafe_queue<SocketTuple> packets("production");
        threadsafe_queue<bdw_http::AlertReport> alerts("alerts");
        CHECK(packets.push(*original));
        packets.close();
        const auto count = filter.count;
        detect_sock_tuple_live(packets, alerts, filter);
        CHECK(filter.count == count + 1 && alerts.size() == 1 && packets.empty());
        auto report = alerts.wait_and_pop();
        CHECK(report->ioc_rules_match == 5 && report->pid == static_cast<uint64_t>(child));
        CHECK(report->process_name.value_or("").find("/check/test ") == 0);
    }
    reload();
    threadsafe_queue<SocketTuple> source("delayed");
    OwnerStage stage(source, filter);
    CHECK(source.push(*original));
    source.close();
    auto early = stage.pop();
    CHECK(early.packet && !stage.pop().packet);
    if (kernel) CHECK(early.status == Status::found && early.pid == static_cast<uint64_t>(child));
    CHECK(write(control[1], "q", 1) == 1);
    close(control[1]);
    int status;
    CHECK(waitpid(child, &status, 0) == child && WIFEXITED(status) && !WEXITSTATUS(status));
    close(session);
    if (kernel) {
        usleep(100000);
        const auto at_exit = calls.load();
        CHECK(detect(early) == Kind::Normal && early.packet->pid == static_cast<uint64_t>(child));
        auto another = std::make_shared<SocketTuple>(*original);
        CHECK(filter.detect_packet(another, 0, true, *re2match::instance().snapshot(), &early)
              == Kind::TcpOutOfWhite && !another->pid);
        CHECK(detect(early, 21) == Kind::TcpOutOfWhite && !early.packet->pid);
        CHECK(detect(early, 0, false) == Kind::TcpOutOfWhite && !early.packet->pid);
        CHECK(calls == at_exit);
    }
    auto late = prepare(*original);
    unknown(late);
    if (kernel) CHECK(late.status == Status::unknown && legacy_calls == 0);

    {
        int replacement = socket(AF_INET, SOCK_STREAM, 0);
        sockaddr_in source_address = local;
        source_address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        source_address.sin_port = htons(original->src_port);
        CHECK(replacement >= 0 && !bind(replacement, (sockaddr *)&source_address, len));
        CHECK(!connect(replacement, (sockaddr *)&local, len));
        int accepted = accept(server, nullptr, nullptr);
        CHECK(accepted >= 0);
        uint64_t current_pid = 0;
        char current_text[256]{};
        if (kernel) {
            CHECK(bdw::owner::lookup(original->src_ip, original->src_port, original->dst_ip,
                                     original->dst_port, 6, current_pid, current_text) == Status::found);
            CHECK(current_pid == static_cast<uint64_t>(getpid()));
        }
        auto recycled = prepare(*original);
        CHECK(recycled.status == (kernel ? Status::unknown : Status::unavailable));
        unknown(recycled);
        CHECK(legacy_calls == 0);
        if (!kernel) {
            // Replay the old SYN via the production queues with a new holder on its port.
            threadsafe_queue<SocketTuple> packets("reused");
            threadsafe_queue<bdw_http::AlertReport> alerts("alerts");
            CHECK(packets.push(*original));
            packets.close();
            detect_sock_tuple_live(packets, alerts, filter);
            CHECK(alerts.size() == 1 && legacy_calls == 0);
            auto report = alerts.wait_and_pop();
            CHECK(report->ioc_rules_match == 6 && report->pid == 0 && report->process_name == "unk");

            // Positive control: the same compatibility provider really would match the whitelist.
            auto datagram = *original;
            datagram.protocol = IPPROTO_UDP;
            datagram.syn_sequence.reset();
            auto udp = prepare(datagram);
            CHECK(detect(udp) == Kind::Normal && udp.packet->pid == static_cast<uint64_t>(getpid()));
            CHECK(udp.packet->p_name == "/check/test" && legacy_calls == 1);
            std::cout << "PASS no SYN fallback and UDP compatibility" << std::endl;
        }
        close(accepted);
        close(replacement);
    }
    close(server);

    filter.suspend_capture();
    const auto stopped_calls = calls.load();
    unknown(early);
    auto stopped = prepare(*original);
    unknown(stopped);
    filter.end_capture();
    original->capture_generation = filter.begin_capture({}, true);
    auto none = prepare(*original);
    unknown(none);
    filter.end_capture();
    original->capture_generation = filter.begin_capture(interfaces, false);
    auto no_lookup = prepare(*original);
    unknown(no_lookup);
    filter.end_capture();
    filter.begin_capture(interfaces, true);
    unknown(early);
    auto old = prepare(*original);
    unknown(old);
    filter.end_capture();
    CHECK(calls == stopped_calls);
    std::cout << "PASS gated lookup and actual SYN" << std::endl;
}
