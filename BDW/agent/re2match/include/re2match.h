#ifndef FIREWALL_FILTER_H
#define FIREWALL_FILTER_H

#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <utility>
#include <vector>
#include <unordered_set>

#include <re2/re2.h>
#include "nlohmann/json.hpp"
#include "../../config/network_defaults.h"

class re2match {
public:
    static re2match &instance();

    re2match(const re2match &) = delete;
    re2match &operator=(const re2match &) = delete;

    struct file_ioc {
        std::string file_name;
        std::string md5;
        std::string full_path;

        file_ioc() = default;
        file_ioc(std::string name, std::string hash, std::string path)
            : file_name(std::move(name)), md5(std::move(hash)), full_path(std::move(path)) {}
    };

    struct Snapshot {
        bool checkNetBlack(const std::string &input) const;
        bool checkNetWhite(const std::string &input) const;
        bool allows_without_owner(const std::string &dst, uint32_t port) const;
        bool checkCommandWhiteIp(const std::string &input, std::string &rule_id) const;
        bool checkCommandIOC(const std::string &input, int &level, std::string &rule_id) const;
        // Run the existing immutable snapshot in order. The named group is
        // also a valid ordinary RE2 expression for text-only history readers.
        bool checkExecIOC(const std::string &raw, const std::string &exec,
                          int &level, std::string &id, bool &wrapper) const {
            wrapper = false;
            for (const auto &rule : commands) {
                const auto &pattern = rule.regex->pattern();
                const bool wrap = pattern.rfind("(?P<bdw_wrap>", 0) == 0;
                if (wrap || pattern.rfind("(?P<bdw_exec>", 0) == 0) {
                    re2::StringPiece hit[2];
                    // Some rules retain a history-only alternative outside
                    // group one. It must never match an embedded command.
                    if (exec.empty() ||
                        !rule.regex->Match(exec, 0, exec.size(), re2::RE2::ANCHOR_START, hit, 2) ||
                        hit[1].empty()) continue;
                } else if (!re2::RE2::PartialMatch(raw, *rule.regex)) continue;
                level = rule.level;
                id = rule.id;
                wrapper = wrap;
                return true;
            }
            return false;
        }

        std::vector<file_ioc> files;
        std::vector<std::string> prefixes;
        int file_ioc_freq = 0;
        std::unordered_set<std::string> file_watch_list;
        std::unordered_set<std::string> file_check_extension;
        std::unordered_set<std::string> if_name;
        bool bpf_on = false;
        bool netstat_bash_on = false;
        unsigned outbound_idle_sec = bdw_config::outbound_idle_sec;

    private:
        friend class re2match;

        struct Rule {
            std::string id;
            int level;
            std::unique_ptr<const re2::RE2> regex;
            bool needs_process = false;
            bool endpoint_only = false;
        };

        std::vector<Rule> net_black;
        std::vector<Rule> net_white;
        bool all_black_endpoint_only = true;
        bool has_endpoint_white = false;
        std::vector<Rule> command_white_ip;
        std::vector<Rule> commands;

        void load_network(const std::vector<std::string> &lines, bool white);
        static bool matches(const std::vector<Rule> &rules, const std::string &input);
    };

    // 每次业务判断固定一份快照，首次成功加载之前返回空指针。
    std::shared_ptr<const Snapshot> snapshot() const noexcept;
    bool reload_rules(const std::string &path) noexcept;
    static bool validate_download(const nlohmann::json &body,
                                  const std::string &expected_query) noexcept;

private:
    re2match() = default;
    static std::shared_ptr<const Snapshot> compile(const nlohmann::json &config, bool download);

    std::mutex writer_;
    std::string last_content_;
    std::shared_ptr<const Snapshot> current_;
};

#endif // FIREWALL_FILTER_H
