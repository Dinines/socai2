#include "../../net_detect/network_owner.h"
#include "re2match.h"
#include "base64.h"
#include "../../net_detect/decision.h"

#include <array>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <future>
#include <thread>

namespace {
using json = nlohmann::json;
using Snapshot = re2match::Snapshot;
using Decision = bdw_http::SocketDetectIndex;

constexpr auto query = "request-1";
constexpr auto target = "192.0.2.8:80_worker";
constexpr auto command = "prefix sample42 suffix";
constexpr auto digest = "0123456789abcdef0123456789abcdef";

json download(bool first) {
    const std::string label = first ? "a" : "b";
    const auto name = label + ".bin";
    json body = {
        {"query_guid", query}, {"rule_version", ""}, {"if_name", "test0"},
        {"file_check_list", {"/check/" + label}},
        {"file_watch_list", {"/watch/" + label}},
        {"file_check_extension", {".bin"}},
        {"file_ioc", json::array({{
            {"id", 1}, {"file_name", name}, {"full_path", "/check/" + label + "/" + name},
            {"md5", digest}
        }})}
    };
    if (first) {
        body["net_ioc"] = {
            {"black_list_hs_rule", {"black-a,192.0.2.8:80_worker",
                                    "both-a,203.0.113.11:443_helper",
                                    "wildcard,198.51.*.*:*_worker*"}},
            {"white_list_hs_rule", {"both-white,203.0.113.11:443_helper",
                                    "ip-a,198.51.100.*:123_demo"}}
        };
        body["command_ioc"] = {
            "cmd-a,1#" + base64_encode(std::string("sample[0-9]+")),
            "fallback,0#" + base64_encode(std::string("sample"))
        };
    } else {
        body["net_ioc"] = {
            {"black_list_hs_rule", {"black-b,192.0.2.8:80_runner"}},
            {"white_list_hs_rule", {"ip-b,192.0.2.8:80_worker"}}
        };
        body["command_ioc"] = {"cmd-b,0#" + base64_encode(std::string("sample42"))};
    }
    return body;
}

json empty_download() {
    auto body = download(true);
    body["net_ioc"]["black_list_hs_rule"] = json::array();
    body["net_ioc"]["white_list_hs_rule"] = json::array();
    for (const auto key : {"command_ioc", "file_ioc", "file_check_list",
                           "file_watch_list", "file_check_extension"}) {
        body[key] = json::array();
    }
    return body;
}

json config(const json &body, int frequency) {
    return {
        {"net_ioc", body.at("net_ioc")}, {"command_ioc", body.at("command_ioc")},
        {"if_name", frequency == 10 ? json("one") : json::array({"two"})},
        {"bpf_on", frequency == 10 ? "on" : "off"},
        {"netstat_bash_on", frequency == 10 ? "off" : "on"},
        {"file_ioc", body.at("file_ioc")},
        {"static_config", {
            {"file_check_list", body.at("file_check_list")},
            {"file_watch_list", body.at("file_watch_list")},
            {"file_check_extension", body.at("file_check_extension")},
            {"file_ioc_detection", frequency}
        }}
    };
}

bool owner_inputs() {
    using net_hs_scanner::owner_pid;
    using net_hs_scanner::owner_text;
    const std::string tcp =
        "tcp 0 0 192.0.2.8:9100 203.0.113.2:4430 ESTABLISHED 10/other\n"
        "tcp 0 0 192.0.2.8:9100 203.0.113.2:443 ESTABLISHED 11/reader\n";
    const std::string udp = "udp 0 0 192.0.2.8:9100 203.0.113.2:53 12/worker\n";
    const std::string missing = "udp 0 0 192.0.2.8:9100 203.0.113.2:53 -\n";
    char out[256]{};
    using namespace std::string_literals;
    return owner_pid(tcp, "203.0.113.2", 9100, 443, 6) == 11 &&
           owner_pid(udp, "203.0.113.2", 9100, 53, 17) == 12 &&
           owner_pid(missing, "203.0.113.2", 9100, 53, 17) == -1 &&
           owner_pid(udp, "203.0.113.2", 910, 53, 17) == -1 &&
           owner_pid(udp, "203.0.113.2", 9100, 53, 6) == -1 &&
           owner_text("/opt/worker\0--arg\0"s, out) && std::string(out) == "/opt/worker --arg " &&
           !owner_text("/opt/worker name\0"s, out) && !owner_text("worker", out) &&
           !owner_text(std::string(256, 'w') + '\0', out) &&
           owner_text("worker\0"s + std::string(300, 'a'), out) && std::string(out).size() == 255;
}

bool validates_downloads() {
    const auto body = download(true);
    const auto valid = [](const json &value) {
        return re2match::validate_download(value, query);
    };
    if (!valid(body) || !valid(download(false)) || !valid(empty_download()) ||
        re2match::validate_download(body, "request-2") || valid(json::object())) {
        return false;
    }
    auto invalid = body;
    invalid.erase("query_guid");
    if (valid(invalid)) {
        return false;
    }
    invalid = body;
    invalid["code"] = 1;
    if (valid(invalid)) {
        return false;
    }
    invalid = body;
    invalid["net_ioc"].erase("white_list_hs_rule");
    if (valid(invalid)) {
        return false;
    }
    invalid = body;
    invalid["file_ioc"][0].erase("id");
    if (valid(invalid)) {
        return false;
    }
    invalid = body;
    invalid["file_watch_list"] = "directory";
    if (valid(invalid)) {
        return false;
    }
    invalid = body;
    invalid["static_config"] = json::object();
    if (valid(invalid)) return false;
    for (auto key : {"bpf_on", "netstat_bash_on", "sys_module", "rc_d", "server_addr", "server_addr_ssl"}) {
        invalid = body;
        invalid[key] = nullptr;
        if (valid(invalid)) return false;
    }
    invalid = body;
    invalid["max_perc"] = "nan";
    if (valid(invalid)) return false;
    invalid["max_perc"] = "0.75";
    invalid["max_kb"] = 2147483648ULL;
    if (valid(invalid)) return false;
    invalid["max_kb"] = 2147483647;
    if (!valid(invalid)) return false;
    invalid["command_ioc"].push_back("broken,1#" + base64_encode(std::string("[")));
    return !valid(invalid);
}

bool write_rules(const std::string &path, const std::string &content) {
    std::ofstream stream(path, std::ios::binary);
    stream << content;
    stream.close();
    return stream.good();
}

bool packet(const Snapshot &rules, const std::string &line, Decision tcp, Decision udp) {
    return net_hs_scanner::decide_packet(rules, line, true) == tcp &&
           net_hs_scanner::decide_packet(rules, line, false) == udp;
}

bool matches(const Snapshot &rules, bool first) {
    std::string id;
    int level = -1;
    const std::string label = first ? "a" : "b";
    const auto name = label + ".bin";
    return rules.checkNetBlack(target) == first &&
           rules.checkNetWhite(target) != first &&
           packet(rules, target, first ? Decision::TcpInBlack : Decision::Normal,
                  first ? Decision::UdpInBlack : Decision::Normal) &&
           rules.checkCommandWhiteIp("192.0.2.8", id) != first &&
           (first || id == "ip-b") &&
           rules.checkCommandIOC(command, level, id) &&
           id == "cmd-" + label && level == (first ? 1 : 0) &&
           rules.files.size() == 1 && rules.files.front().file_name == name &&
           rules.files.front().full_path == "/check/" + label + "/" + name &&
           rules.files.front().md5 == digest &&
           rules.prefixes == std::vector<std::string>{"/check/" + label, "/watch/" + label} &&
           rules.file_watch_list == std::unordered_set<std::string>{"/watch/" + label} &&
           rules.if_name == std::unordered_set<std::string>{first ? "one" : "two"} &&
           rules.bpf_on == first && rules.netstat_bash_on != first &&
           rules.file_ioc_freq == (first ? 10 : 20);
}

bool matching_semantics(const Snapshot &rules) {
    std::string id;
    int level = -1;
    return rules.checkNetBlack("203.0.113.11:443_helper") &&
           rules.checkNetWhite("203.0.113.11:443_helper") &&
           packet(rules, "203.0.113.11:443_helper", Decision::TcpInBlack, Decision::UdpInBlack) &&
           packet(rules, "192.0.2.9:80_worker", Decision::TcpOutOfWhite, Decision::UdpOutOfWhite) &&
           !rules.checkNetBlack("192.0.2.9:80_worker") &&
           !rules.checkNetBlack("192.0.2.8:81_worker") &&
           !rules.checkNetBlack("192.0.2.8:80_worker2") &&
           rules.checkNetBlack("198.51.100.3:123_worker2") &&
           !rules.checkNetBlack("198.51.100.3:123_runner") &&
           rules.checkCommandWhiteIp("198.51.100.3", id) && id == "ip-a" &&
           !rules.checkCommandWhiteIp("198.51.100.3:123", id) &&
           rules.checkCommandIOC("sample", level, id) && id == "fallback" && level == 0 &&
           !rules.checkCommandIOC("other", level, id);
}

bool concurrent_readers(re2match &matcher, const std::string &path,
                        const std::string &a, const std::string &b) {
    std::atomic<int> ready{0};
    std::array<std::future<bool>, 4> readers;
    std::promise<void> published;
    const auto gate = published.get_future().share();
    for (auto &reader : readers) {
        reader = std::async(std::launch::async, [&, gate] {
            const auto retained = matcher.snapshot();
            ++ready;
            gate.wait();
            for (int i = 0; i < 256; ++i) {
                const auto current = matcher.snapshot();
                if (!current || (!matches(*current, true) && !matches(*current, false))) {
                    return false;
                }
            }
            return retained && matches(*retained, true);
        });
    }
    while (ready.load() != static_cast<int>(readers.size())) {
        std::this_thread::yield();
    }
    bool ok = write_rules(path, b) && matcher.reload_rules(path);
    published.set_value();
    for (int i = 0; i < 31 && ok; ++i) {
        ok = write_rules(path, i % 2 == 0 ? a : b) && matcher.reload_rules(path);
    }
    for (auto &reader : readers) {
        ok = reader.get() && ok;
    }
    return ok;
}

bool run(const std::string &path) {
    auto &matcher = re2match::instance();
    const auto a = config(download(true), 10);
    const auto b = config(download(false), 20);
    const auto load = [&](const json &value) {
        return write_rules(path, value.dump()) && matcher.reload_rules(path);
    };
    if (matcher.snapshot() || matcher.reload_rules(path) || matcher.snapshot() || !load(a)) {
        return false;
    }
    const auto old = matcher.snapshot();
    if (!old || !matches(*old, true) || !matching_semantics(*old) ||
        !load(a) || matcher.snapshot() != old) {
        return false;
    }
    if (old->file_check_extension != std::unordered_set<std::string>{".bin"}) return false;
    auto no_interface = b;
    no_interface["bpf_on"] = "on";
    for (const auto &field : json::array({"", nullptr, "  ", "\t", "eth_placeholder", json::array(),
                                          json::array({"", "eth_placeholder"})})) {
        no_interface["if_name"] = field;
        if (!load(no_interface) || !matcher.snapshot()->if_name.empty()) return false;
    }
    no_interface["if_name"] = json::array({"", "eth_placeholder", "lo"});
    if (!load(no_interface) || matcher.snapshot()->if_name != std::unordered_set<std::string>{"lo"}) return false;
    auto legacy = b;
    legacy["static_config"].erase("file_check_extension");
    if (!load(legacy) || !matches(*matcher.snapshot(), false) || !load(a)) return false;
    const auto restored = matcher.snapshot();
    auto missing = b;
    missing["net_ioc"].erase("black_list_hs_rule");
    auto broken = b;
    broken["command_ioc"].push_back("bad,1#" + base64_encode(std::string("[")));
    auto bad_capture = b;
    bad_capture["bpf_on"] = 1;
    auto bad_network = b;
    bad_network["net_ioc"]["white_list_hs_rule"].push_back("bad,192.0.2.8:80_[");
    for (const auto &invalid : {missing.dump(), broken.dump(), bad_network.dump(), bad_capture.dump(), std::string("{")}) {
        if (!write_rules(path, invalid) || matcher.reload_rules(path) || matcher.snapshot() != restored) {
            return false;
        }
    }
    if (!load(b)) {
        return false;
    }
    const auto current = matcher.snapshot();
    if (!current || !matches(*current, false) || !matches(*old, true) ||
        current->checkNetBlack("198.51.100.3:123_worker2") ||
        !load(a) || !concurrent_readers(matcher, path, a.dump(), b.dump())) {
        return false;
    }
    auto restricted = b;
    restricted["net_ioc"]["white_list_hs_rule"] = {
        "1,203.0.113.1:443_worker.v1", "2,203.0.113.2:443_/opt/worker",
        "3,203.0.113.3:443_*", "4,203.0.113.4:443_reader*",
        "5,203.0.113.5:443_[a-z]+", "6,203.0.113.6:443_", "7,203.0.113.7:443_worker+"
    };
    if (!load(restricted)) return false;
    const auto policy = matcher.snapshot();
    const auto allow = [&](int host, const char* value) {
        return policy->checkNetWhite("203.0.113." + std::to_string(host) + ":443_" + value);
    };
    std::string matched;
    if (!allow(1, "worker.v1") || !allow(1, "/opt/tools/worker.v1 --flag ") ||
        allow(1, "workerXv1") || allow(1, "worker.v11") || allow(1, "/other /opt/worker.v1") ||
        allow(1, "unk") || allow(1, "") || !allow(2, "/opt/worker --flag") ||
        allow(2, "/other/worker") || allow(2, "worker") || !allow(3, "unk") ||
        !allow(3, "") || !allow(4, "reader9") || !allow(5, "program") || allow(5, "unk") ||
        !allow(6, "") || allow(6, "worker") || !allow(7, "workerr") ||
        !policy->checkCommandWhiteIp("203.0.113.2", matched) || matched != "2" ||
        !packet(*policy, "203.0.113.1:443_/usr/bin/worker.v1 x", Decision::Normal, Decision::Normal) ||
        !packet(*policy, "203.0.113.1:80_worker.v1", Decision::TcpOutOfWhite, Decision::UdpOutOfWhite)) {
        return false;
    }
    if (!load(config(empty_download(), 30))) {
        return false;
    }
    const auto empty = matcher.snapshot();
    std::string id;
    int level = -1;
    return empty && !empty->checkNetBlack(target) && !empty->checkNetWhite(target) &&
           packet(*empty, target, Decision::TcpOutOfWhite, Decision::UdpOutOfWhite) &&
           !empty->checkCommandWhiteIp("198.51.100.3", id) &&
           !empty->checkCommandIOC(command, level, id) &&
           empty->files.empty() && empty->prefixes.empty() && empty->file_ioc_freq == 30 &&
           matches(*old, true) && matches(*current, false);
}
} // namespace

int main() {
    if (!owner_inputs() || !validates_downloads()) {
        std::puts("FAIL rules download");
        return 1;
    }
    std::string directory = "./rules-XXXXXX";
    if (!mkdtemp(directory.data())) {
        return 2;
    }
    bool ok = false;
    try {
        ok = run(directory + "/config.json");
    } catch (...) {
        ok = false;
    }
    std::error_code error;
    std::filesystem::remove_all(directory, error);
    ok = ok && !error;
    std::puts(ok ? "PASS rules" : "FAIL rules snapshot");
    return ok ? 0 : 3;
}
