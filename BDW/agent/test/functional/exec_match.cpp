// Synthetic inputs only. Use the client's actual rule loader, RE2, submit
// callback, merge buffer and queue. Never open BPF, a shell or a connection.
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <initializer_list>
#include <string>
#include <thread>

#include "base64.h"
#include "command_input.hpp"

namespace {
using bdw_commands::Args;
using bdw_http::AlertReport;
using bdw_http::AlertTemplate;
using Key = bdw_exec_identity;
using Json = nlohmann::json;

// Active even under -DNDEBUG. Do not print rules, arguments or reports.
void check(bool ok, int line) {
    if (!ok) {
        std::fprintf(stderr, "exec_match check failed at line %d\n", line);
        std::exit(EXIT_FAILURE);
    }
}
#define REQUIRE(condition) check(static_cast<bool>(condition), __LINE__)

void load_rules() {
    auto rules = Json::array();
    auto add = [&](const std::string& id, int level, const std::string& pattern) {
        rules.push_back(id + "," + std::to_string(level) + "#" + base64_encode(pattern));
    };
    // The second alternative is for text-only readers. It has no group 1.
    add("program", 1, "(?P<bdw_exec>demo list all$)|^history-only$");
    add("later", 0, "(?P<bdw_exec>demo list all$)");
    add("interpreter", 0, "(?P<bdw_exec>python3 -c )");
    add("alias", 0, "(?P<bdw_exec>awk )");
    add("transfer", 0, "(?P<bdw_exec>wget )");
    add("content", 1, "custom phrase");
    add("shell", 0, "(?P<bdw_wrap>(?:bash|zsh) -c )");
    const Json config = {
        {"command_ioc", rules},
        {"net_ioc", {{"black_list_hs_rule", Json::array()},
                     {"white_list_hs_rule", Json::array({"allow,192.0.2.1:*_*"})}}},
        {"file_ioc", Json::array()},
        {"static_config", {{"file_check_list", Json::array()},
                           {"file_watch_list", Json::array()}, {"file_ioc_detection", 0}}}
    };
    const char* file = "exec-match.json";
    std::ofstream out(file);
    out << config.dump();
    out.close();
    REQUIRE(out.good());
    const bool loaded = re2match::instance().reload_rules(file);
    REQUIRE(std::remove(file) == 0);
    REQUIRE(loaded);
    auto snapshot = re2match::instance().snapshot();
    REQUIRE(snapshot);
    const std::string history = "history-only";
    const auto report = bdw_commands::match(*snapshot, {history}, &history);
    REQUIRE(report && report->rule_id == "program");
    REQUIRE(!bdw_commands::match(*snapshot, {history}, nullptr, nullptr, history));
}

constexpr Key root{101, 1}, launcher{102, 101}, leaf{103, 102}, sibling{104, 102};

struct Run {
    threadsafe_queue<AlertReport> queue{"exec-match"};
    bdw_commands::ExecConsumer consumer{queue, {}};

    void send(const std::string& image, const Args& args, unsigned long long time = 100,
              std::initializer_list<Key> chain = {root}) {
        bdw_exec_meta meta{};
        REQUIRE(image.size() < sizeof(meta.image) && chain.size() <= 5);
        std::copy(image.begin(), image.end(), meta.image);
        std::copy(chain.begin(), chain.end(), meta.chain);
        meta.time_ns = time;
        std::string bytes;
        for (const auto& arg : args) {
            bytes += arg;
            bytes += '\0';
        }
        bdw_commands::submit(bytes.data(), bytes.size(), &meta, &consumer);
    }

    AlertReport take(const std::string& rule, const char* level = "compromised",
                     AlertTemplate category = AlertTemplate::IOCsCommand) {
        AlertReport report{};
        REQUIRE(queue.try_pop(report));
        REQUIRE(report.rule_id == rule && report.alert_level == level);
        REQUIRE(report.detection_source == bdw_http::DetectionSource::RealTimeCommand);
        REQUIRE(report.alert_template_category == category);
        REQUIRE(report.process_name && report.process_name->find("MASK_ME") == std::string::npos);
        return report;
    }

    void finish() {
        consumer.merge.flush(consumer);
        REQUIRE(queue.empty());
        const auto counters = queue.counters();
        REQUIRE(!counters.rejected_closed && !counters.rejected_full);
    }
};

void program_and_arguments() {
    Run r;
    r.send("other", {"demo", "list", "all"});             // spoofed argv[0]
    r.send("other", {"other", "demo", "list", "all"}); // unanchored substring
    r.send("demo", {"demo", "list all"});                // one argument
    r.send("demo", {"demo", "list", "", "all"});
    r.send("python3.debug", {"python3", "-c", "MASK_ME"});
    r.finish();
    r.send("demo", {"/opt/demo", "list", "all"});
    REQUIRE(r.take("program").process_name == "/opt/demo list all");
    r.send("demo", {"other", "list", "all"});
    REQUIRE(r.take("program").process_name == "demo list all");
    r.send("mawk", {"/usr/bin/awk", "sample"});
    r.take("alias", "watching");
    r.send("python3.11", {"python3", "-c", "MASK_ME"});
    REQUIRE(r.take("interpreter", "watching").process_name == "python3 -c [redacted]");
    r.send("other", {"other", "custom phrase"});  // custom rules retain raw spacing
    r.take("content");
    r.finish();
}

void download_priority() {
    Run r;
    r.send("wget", {"wget", "http://192.0.2.1/allowed", "http://192.0.2.2/next"});
    r.finish();
    r.send("wget", {"wget", "--header", "MASK_ME", "http://192.0.2.2/item?x=MASK_ME"});
    const auto download = r.take("", "compromised", AlertTemplate::RemoteResourceGet);
    REQUIRE(download.dst_addr == "192.0.2.2" && download.file_name == "item");
    r.send("wget", {"wget", "https://example.invalid/item"});
    r.take("transfer", "watching");
    r.finish();
}

void launches() {
    const Args shell{"bash", "-c", "MASK_ME"};
    const Args specific{"demo", "list", "all"};
    {
        Run r;
        r.send("bash", shell);
        r.send("zsh", {"zsh", "-c", "MASK_ME"}, 101, {launcher, root});
        REQUIRE(r.queue.empty());
        r.send("demo", specific, 102, {leaf, launcher, root});
        r.send("demo", specific, 103, {sibling, launcher, root});
        r.send("demo", specific, 104, {leaf, launcher, root});
        for (int i = 0; i < 3; ++i) r.take("program");
        r.finish();
    }
    {
        Run r;
        r.send("env", {"env", "other", "custom phrase"});
        REQUIRE(r.queue.empty());
        r.send("other", {"other", "custom phrase"}, 101, {root}); // same PID, new image
        REQUIRE(r.take("content").process_name == "other custom phrase");
        r.finish();
    }
    {
        Run r;
        r.send("env", {"env", "custom phrase"});
        r.send("demo", specific, 101, {launcher, root});
        r.take("program");
        r.consumer.merge.flush(r.consumer);
        r.take("content"); // a different concrete rule must survive
        r.finish();
    }
    {
        Run r;
        r.send("bash", shell);
        r.send("demo", specific, 102, {leaf, {}, root});
        r.send("demo", specific, 103, {{root.pid, 101}});
        r.take("program");
        r.take("program");
        r.consumer.merge.expire(100 + 350'000'000ULL - 1, r.consumer);
        REQUIRE(r.queue.empty());
        r.consumer.merge.expire(100 + 350'000'000ULL, r.consumer);
        r.take("shell", "watching");
        r.send("bash", shell, 400'000'000, {{}});
        r.take("shell", "watching"); // unknown owner is delivered immediately
        r.finish();
    }
}
} // namespace

int main() {
    load_rules();
    program_and_arguments();
    download_priority();
    launches();
}
