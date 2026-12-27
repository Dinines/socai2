#include "net_detect.h"
#include <iostream>
#include <optional>

#define CHECK(expr) do { if (!(expr)) { \
    std::cerr << "failed at line " << __LINE__ << ": " #expr << '\n'; return 1; \
} } while (false)

namespace {
using bdw::owner::Status;
using bdw_http::SocketTuple;
using Decision = bdw_http::SocketDetectIndex;
using net_hs_scanner::PacketFilter;

int queries = 0, fallbacks = 0, stops = 0;
unsigned current_index = 7;
Status result = Status::found;
bool fallback_ok = true;
const char *owner = "/bin/reader";
uint32_t expected_port = 443;

unsigned index_for(const char *name) {
    return std::string(name) == "fixture" ? current_index : 0;
}

Status lookup(const std::string &src, uint32_t sport, const std::string &dst,
              uint32_t dport, uint16_t protocol, uint64_t &pid, char (&text)[256]) {
    ++queries;
    if (src != "192.0.2.1" || sport != 41000 || dst != "203.0.113.2" ||
        dport != expected_port || (protocol != 6 && protocol != 17)) std::abort();
    // Deliberately leave tempting stale values even on unknown/unavailable.
    pid = 12;
    std::strcpy(text, owner);
    return result;
}

Status lookup_syn(const std::string &src, uint32_t sport, const std::string &dst,
                  uint32_t dport, uint32_t seq, uint64_t &pid, char (&text)[256]) {
    if (seq != 123) std::abort();
    return lookup(src, sport, dst, dport, 6, pid, text);
}

int legacy(const SocketTuple &, char (&text)[256]) {
    ++fallbacks;
    std::strcpy(text, "/bin/legacy");
    return fallback_ok ? 31 : -1;
}

void stop() { ++stops; }

bool load_rules(const char *white = nullptr, const char *black = nullptr,
                std::optional<nlohmann::json> idle = std::nullopt) {
    auto config = nlohmann::json::parse(R"({
        "if_name":"fixture", "bpf_on":"on", "netstat_bash_on":"on",
        "net_ioc":{"black_list_hs_rule":["b,203.0.113.2:443_/bin/legacy"],
                   "white_list_hs_rule":["w,203.0.113.2:443_reader","u,203.0.113.2:443_unk",
                                         "both,203.0.113.2:443_legacy"]},
        "file_ioc":[], "command_ioc":[],
        "static_config":{"file_check_list":[],"file_watch_list":[],"file_ioc_detection":0}
    })");
    if (idle) config["static_config"]["outbound_idle_sec"] = *idle;
    if (white) {
        auto &network = config["net_ioc"];
        network["white_list_hs_rule"] = nlohmann::json::array({white});
        network["black_list_hs_rule"] = nlohmann::json::array();
        if (black) network["black_list_hs_rule"].push_back(black);
    }
    std::ofstream out("owner-fixture.json");
    out << config;
    out.close();
    return out.good() && re2match::instance().reload_rules("owner-fixture.json");
}
} // namespace

int main() {
    using net_hs_scanner::owner_pid;
    const std::string one = "tcp 0 0 192.0.2.1:41000 203.0.113.2:443 ESTABLISHED 12/reader\n";
    const std::string other = "tcp 0 0 192.0.2.3:41000 203.0.113.2:443 ESTABLISHED 13/other\n";
    const std::string hidden = "tcp 0 0 192.0.2.1:41000 203.0.113.2:443 ESTABLISHED -\n";
    auto parse = [](const std::string &rows) {
        return owner_pid(rows, "203.0.113.2", 41000, 443, 6, "192.0.2.1");
    };
    CHECK(parse(one) == 12);
    CHECK(parse(other) < 0 && parse(other + one) == 12);
    CHECK(parse(one + one) < 0 && parse(one + hidden) < 0 && parse(hidden + one) < 0);

    CHECK(load_rules());
    const auto rules = re2match::instance().snapshot();
    CHECK(rules && rules->outbound_idle_sec == 30);
    CHECK(load_rules(nullptr, nullptr, 1));
    const auto shortest = re2match::instance().snapshot();
    CHECK(shortest->outbound_idle_sec == 1 && rules->outbound_idle_sec == 30);
    // A bad local value must not publish the accompanying replacement whitelist.
    const nlohmann::json invalid = {0, -1, 86401, 4294967297ULL, 1.5, "30", true, nullptr};
    for (const auto &value : invalid) {
        CHECK(!load_rules("w,203.0.113.2:443_*", nullptr, value));
        CHECK(re2match::instance().snapshot() == shortest);
    }
    CHECK(load_rules(nullptr, nullptr, 86400));
    CHECK(re2match::instance().snapshot()->outbound_idle_sec == 86400);
    CHECK(load_rules());
    CHECK(re2match::instance().snapshot()->outbound_idle_sec == 30);
    auto sc = std::make_shared<SocketTuple>();
    sc->src_ip = "192.0.2.1";
    sc->src_port = 41000;
    sc->dst_ip = "203.0.113.2";
    sc->dst_port = 443;
    sc->protocol = 6;
    sc->adapter = 7;
    PacketFilter filter(lookup, stop, index_for, legacy);
    const net_hs_scanner::Interfaces interfaces{{7, "fixture"}};
    sc->capture_generation = filter.begin_capture(interfaces, true);
    const nlohmann::json wire = *sc;
    CHECK(!wire.contains("capture_generation") && wire.at("adapter") == 7);
    auto detect = [&](int backlog = 0, bool enabled = true) {
        return filter.detect_packet(sc, backlog, enabled, *rules);
    };
    auto unknown = [&] { return !sc->pid && sc->p_name == "unk" && sc->p_command == "unk"; };

    CHECK(detect(20) == Decision::Normal && sc->pid == 12 && sc->p_name == "/bin/reader");
    result = Status::unknown;
    CHECK(detect() == Decision::TcpOutOfWhite && unknown());
    CHECK(queries == 2 && fallbacks == 0);
    result = Status::unavailable;
    CHECK(detect() == Decision::TcpInBlack && sc->pid == 31 && sc->p_name == "/bin/legacy");
    fallback_ok = false;
    CHECK(detect() == Decision::TcpOutOfWhite && unknown());
    CHECK(queries == 4 && fallbacks == 2);
    fallback_ok = true;
    CHECK(detect(21) == Decision::TcpOutOfWhite && unknown());
    CHECK(detect(0, false) == Decision::TcpOutOfWhite && unknown());
    current_index = 8;
    CHECK(detect() == Decision::TcpOutOfWhite && unknown());
    current_index = 7;
    sc->adapter = 0;
    CHECK(detect() == Decision::TcpOutOfWhite && unknown());
    sc->adapter = 7;
    filter.suspend_capture();
    CHECK(detect() == Decision::TcpOutOfWhite && unknown());
    filter.end_capture();
    sc->capture_generation = filter.begin_capture(interfaces, false);
    CHECK(detect() == Decision::TcpOutOfWhite && unknown());
    filter.end_capture();
    const auto next = filter.begin_capture(interfaces, true);
    CHECK(detect() == Decision::TcpOutOfWhite && unknown());
    CHECK(stops == 2 && queries == 4 && fallbacks == 2);
    sc->capture_generation = next;
    sc->protocol = 17;
    threadsafe_queue<SocketTuple> packets("synthetic");
    threadsafe_queue<bdw_http::AlertReport> alerts("local");
    CHECK(packets.push(*sc));
    packets.close();
    const auto count = filter.count;
    net_hs_scanner::detect_sock_tuple_live(packets, alerts, filter);
    CHECK(filter.count == count + 1 && alerts.size() == 1 && packets.empty());
    auto report = alerts.wait_and_pop();
    CHECK(report->ioc_rules_match == 7 && report->pid == 31 && report->process_name == "/bin/legacy");
    filter.end_capture();
    CHECK(detect() == Decision::UdpOutOfWhite && unknown());
    CHECK(stops == 3 && queries == 5 && fallbacks == 3);
    PacketFilter compatibility(legacy);
    CHECK(compatibility.detect_packet(sc, 0, true, *rules) == Decision::UdpInBlack);
    CHECK(fallbacks == 4 && queries == 5);

    // Keep the destination fixed while changing only the process or policy.
    PacketFilter live(lookup, stop, index_for, legacy, lookup_syn);
    sc->capture_generation = live.begin_capture(interfaces, true);
    queries = fallbacks = 0;
    result = Status::found;
    constexpr auto named = "w,203.0.113.2:443_reader";
    constexpr auto wildcard = "w,203.0.113.2:443_*";
    auto snapshot = [] { return re2match::instance().snapshot(); };
    auto udp = [&] { return live.detect_packet(sc, 0, true, *snapshot()); };
    CHECK(load_rules(named));
    CHECK(!snapshot()->allows_without_owner(sc->dst_ip, 443));
    CHECK(udp() == Decision::Normal && sc->pid == 12 && queries == 1);
    owner = "/bin/writer";
    CHECK(udp() == Decision::UdpOutOfWhite && sc->p_name == owner && queries == 2);
    CHECK(load_rules(wildcard, "b,203.0.113.2:80_*"));
    CHECK(snapshot()->allows_without_owner(sc->dst_ip, 443));
    CHECK(!snapshot()->allows_without_owner(sc->dst_ip, 444));
    CHECK(!snapshot()->allows_without_owner("203.0.113.3", 443));
    owner = "/bin/reader arg\nnext";
    CHECK(udp() == Decision::Normal && unknown() && queries == 2);
    sc->dst_port = expected_port = 444;
    CHECK(udp() == Decision::UdpOutOfWhite && sc->p_name == owner && queries == 3);
    sc->dst_port = expected_port = 443;
    owner = "/bin/reader";
    CHECK(load_rules(wildcard, "b,203.0.113.2:443_/bin/reader"));
    CHECK(!snapshot()->allows_without_owner(sc->dst_ip, 443));
    CHECK(udp() == Decision::UdpInBlack && sc->pid == 12 && queries == 4);
    CHECK(load_rules(wildcard, "b,192.0.2.[0-9]:443_/bin/reader"));
    CHECK(!snapshot()->allows_without_owner(sc->dst_ip, 443));
    CHECK(udp() == Decision::Normal && sc->pid == 12 && queries == 5);
    for (auto explicit_rule : {"w,203.0.113.2:443_", "w,203.0.113.2:443_**"}) {
        CHECK(load_rules(explicit_rule));
        CHECK(!snapshot()->allows_without_owner(sc->dst_ip, 443));
    }

    sc->protocol = 6;
    sc->syn_sequence = 123;
    auto prepare = [&] {
        PacketFilter::Pending item{};
        item.packet = std::make_shared<SocketTuple>(*sc);
        live.prepare(item, 0);
        return item;
    };
    auto tcp = [&](PacketFilter::Pending &item) {
        return live.detect_packet(item.packet, 0, true, *snapshot(), &item);
    };
    CHECK(load_rules("w,203.0.113.2:*_*"));
    auto skipped = prepare();
    CHECK(queries == 5 && tcp(skipped) == Decision::Normal && !skipped.packet->pid);
    auto pending = prepare();
    CHECK(queries == 5);
    // A prior wildcard must not authorize a packet under a new named rule.
    CHECK(load_rules(named));
    CHECK(tcp(pending) == Decision::TcpOutOfWhite && !pending.packet->pid && queries == 5);
    auto fresh = prepare();
    CHECK(queries == 6 && tcp(fresh) == Decision::Normal && fresh.packet->pid == 12);
    auto stale = prepare();
    CHECK(queries == 7);
    CHECK(load_rules(wildcard, "b,203.0.113.2:443_*"));
    CHECK(tcp(stale) == Decision::TcpInBlack && !stale.packet->pid);
    CHECK(queries == 7 && fallbacks == 0);
    live.end_capture();
}
