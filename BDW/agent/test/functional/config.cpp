#include "confid.h"

#include <csignal>
#include <poll.h>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <sys/resource.h>
#include <sys/wait.h>

namespace {
    using confid_::ConfigManager;
    using confid_::json;

    std::string readFile(const std::string &path) {
        std::ifstream stream(path, std::ios::binary);
        return {std::istreambuf_iterator<char>(stream), std::istreambuf_iterator<char>()};
    }

    json initialConfig() {
        return {
            {"agent_guid", "agent"}, {"rule_guid", "rule"}, {"rule_version", "v1"},
            {"ssl_on", "off"}, {"ssl_key", ""}, {"server_addr", "old"},
            {"server_addr_ssl", "old-ssl"}, {"investigation_shell_addr", "shell"},
            {"device_category", "test"}, {"deploy_mode", "test"}, {"client_version", "v1"},
            {"license_guid", "license"}, {"host_status", "active"}, {"rc_d", "old"},
            {"max_kb", 10}, {"max_perc", "0.5"}, {"sys_module", "old"},
            {"bpf_on", "off"}, {"net_summary_on", "off"}, {"netstat_bash_on", "off"},
            {"if_name", "old"}, {"command_line_config", {{"net_ls", "net"}}},
            {"static_config", {{"cache_sync", 30}}}
        };
    }

    std::string update(char version) {
        const std::string label(1, version);
        const json rule = {
            {"if_name", label}, {"bpf_on", "on"}, {"netstat_bash_on", "on"},
            {"server_addr", label}, {"server_addr_ssl", label}, {"sys_module", label},
            {"rc_d", label}, {"max_kb", "20"}, {"max_perc", 0.75},
            {"command_ioc", std::string(16384, version)},
            {"file_ioc", json::array({{{"file_name", label}, {"full_path", label},
                                       {"id", 1}, {"md5", label}}})},
            {"net_ioc", {{"black_list_hs_rule", label}, {"white_list_hs_rule", label}}},
            {"static_config", {{"file_check_list", label}, {"file_watch_list", label},
                               {"file_check_extension", label}, {"cache_sync", 99}}}
        };
        return rule.dump();
    }

    bool onlyConfig(const std::string &path) {
        const auto directory = std::filesystem::path(path).parent_path();
        for (const auto &entry : std::filesystem::directory_iterator(directory)) {
            if (entry.path() != path) {
                return false;
            }
        }
        return true;
    }

    bool retryAfterShortWrite(ConfigManager &manager, const std::string &path,
                              const std::string &candidate) {
        const auto original = readFile(path);
        struct stat before{}, after{};
        struct rlimit limit{};
        if (stat(path.c_str(), &before) != 0 || getrlimit(RLIMIT_FSIZE, &limit) != 0 ||
            std::signal(SIGXFSZ, SIG_IGN) == SIG_ERR) {
            return false;
        }
        const rlimit restricted{64, limit.rlim_max};
        if (setrlimit(RLIMIT_FSIZE, &restricted) != 0) {
            return false;
        }
        bool failed = false;
        try {
            manager.updateConfig(candidate);
        } catch (const confid_::ConfigException &) {
            failed = true;
        }
        if (setrlimit(RLIMIT_FSIZE, &limit) != 0 || !failed || readFile(path) != original ||
            !onlyConfig(path) || manager.getServerAddr() != "old" ||
            manager.getBpfOn() || manager.max_kb_ != 10 || !manager.getCommandIoc().empty()) {
            return false;
        }
        const auto result = manager.updateConfig(candidate);
        if (!result.has_changes || !result.server_addr_changed || !result.if_name_changed ||
            !result.bpf_on_changed || !result.netstat_on_changed || !result.command_ioc_changed ||
            !result.file_ioc_changed || !result.net_ioc_changed || !result.static_config_changed ||
            manager.updateConfig(candidate).has_changes || !onlyConfig(path) ||
            stat(path.c_str(), &after) != 0 || before.st_ino == after.st_ino ||
            before.st_uid != after.st_uid || before.st_gid != after.st_gid ||
            (after.st_mode & 07777) != 0640) {
            return false;
        }

        const auto saved = json::parse(readFile(path));
        if (saved.at("client_version") != manager.getClientVersion()) return false;
        const ConfigManager reader(path);
        return saved.at("if_name") == json::array({"A"}) &&
               saved.at("max_kb") == 20 && saved.at("max_perc") == "0.750000" &&
               saved.at("command_line_config").at("net_ls") == json::array({"net"}) &&
               saved.at("file_ioc").at(0).at("file_name") == "A" &&
               saved.at("net_ioc").at("black_list_hs_rule") == json::array({"A"}) &&
               saved.at("static_config").at("file_watch_list") == json::array({"A"}) &&
               reader.getServerAddr() == "A" && reader.getRuleVersion() == "v1" &&
               reader.getStaticConfig().cache_sync == 30 && reader.task_map_.at(1) == 30;
    }

    bool concurrentReads(ConfigManager &manager, const std::string &path,
                         const std::string &first, const std::string &second) {
        const auto a = readFile(path);
        if (!manager.updateConfig(second).has_changes) {
            return false;
        }
        const auto b = readFile(path);
        if (a == b || !manager.updateConfig(first).has_changes) {
            return false;
        }

        const pid_t child = fork();
        if (child < 0) {
            return false;
        }
        if (child == 0) {
            try {
                for (int i = 0; i < 64; ++i) {
                    if (!manager.updateConfig(i % 2 == 0 ? second : first).has_changes) {
                        _exit(1);
                    }
                }
                _exit(0);
            } catch (...) {
                _exit(1);
            }
        }

        bool complete = true;
        int status = 0;
        pid_t ended;
        do {
            const auto observed = readFile(path);
            complete = complete && (observed == a || observed == b);
            ended = waitpid(child, &status, WNOHANG);
        } while (ended == 0 || (ended < 0 && errno == EINTR));
        return ended == child && WIFEXITED(status) && WEXITSTATUS(status) == 0 &&
               complete && readFile(path) == a && onlyConfig(path);
    }

    bool intervalUpdates(ConfigManager &manager, const std::string &path, const std::string &first) {
        auto payload = json::parse(first);
        auto &fields = payload.at("static_config");
        auto expected = manager.task_map_;
        const auto set = [&](const char *key, int value, int lo, int hi) {
            fields[key] = value;
            for (int i = lo; i <= hi; ++i) expected.at(i) = value;
            const auto changes = manager.updateConfig(payload.dump());
            const ConfigManager stored(path);
            return changes.has_changes && changes.static_config_changed &&
                   manager.task_map_ == expected && stored.task_map_ == expected &&
                   !manager.updateConfig(payload.dump()).has_changes;
        };
        if (!set("rule_update", 45, 2, 2) || !set("file_check_freq", 47, 3, 3) ||
            !set("schedule_investigation", 48, 4, 7) || !set("rule_update", 0, 2, 2)) return false;
        const auto current = readFile(path);
        const auto saved = json::parse(current).at("static_config");
        if (saved.contains("rule_update") || saved.at("rules_update") != 0 ||
            manager.updateConfig(first).has_changes || manager.task_map_ != expected) return false;

        // No partial application when another field is invalid.
        fields["rule_update"] = 63;
        for (const auto &bad : json::array({-1, nullptr, false, 1.5, "90", 2147483648ULL, 18446744073709551615ULL})) {
            fields["file_check_freq"] = bad;
            try {
                manager.updateConfig(payload.dump());
                return false;
            } catch (const confid_::ConfigException &) {}
            if (manager.task_map_ != expected || readFile(path) != current ||
                manager.getStaticConfig().rules_update != 0) return false;
        }
        return true;
    }

    // The child opens a fresh descriptor. Holding the directory lock across rename
    // verifies that a reader arriving after replacement is still excluded.
    bool checkLock(const std::string &path, bool childWrites, bool parentWrites) {
        int sync[2];
        if (::pipe(sync) != 0) return false;
        const auto dir = std::filesystem::path(path).parent_path();
        const int fd = ::open(dir.c_str(), O_DIRECTORY | O_RDONLY | O_CLOEXEC);
        if (fd < 0 || flock(fd, parentWrites ? LOCK_EX : LOCK_SH) != 0) return false;
        auto replacement = initialConfig();
        replacement["static_config"]["inv_workers"] = 3;
        const std::string expected = replacement.dump();
        if (parentWrites) {
            const auto swap = path + ".swap";
            std::ofstream(swap) << expected;
            if (::chmod(swap.c_str(), 0640) != 0 || ::rename(swap.c_str(), path.c_str()) != 0)
                return false;
        }
        const auto pid = ::fork();
        if (pid < 0) return false;
        if (pid == 0) {
            ::close(fd);
            ::close(sync[0]);
            if (::write(sync[1], "s", 1) != 1) _exit(2);
            const bool ok = childWrites ? confid_::replaceConfigFile(path, expected)
                                        : ConfigManager(path).getStaticConfig().inv_workers == 3;
            _exit(ok && ::write(sync[1], "f", 1) == 1 ? 0 : 3);
        }
        ::close(sync[1]);
        char marker;
        bool ok = ::read(sync[0], &marker, 1) == 1 && marker == 's';
        const bool blocked = childWrites || parentWrites;
        pollfd item{sync[0], POLLIN, 0};
        ok = ok && ::poll(&item, 1, blocked ? 100 : 2000) == (blocked ? 0 : 1);
        ::close(fd);
        int status = 0;
        ok = (::waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0) && ok;
        ::close(sync[0]);
        return ok && readFile(path) == expected;
    }

    bool localSettings(const std::string &path) {
        const ConfigManager legacy(path);
        if (legacy.getStaticConfig().inv_workers != bdw_config::inv_workers ||
            legacy.getStaticConfig().inv_timeout_sec != bdw_config::inv_timeout_sec) return false;
        if (!checkLock(path, false, true) || !checkLock(path, true, false) ||
            !checkLock(path, false, false)) return false;
        auto cfg = initialConfig();
        for (const auto &value : json::array({0, -1, 1.5, "two", 51, 18446744073709551615ULL})) {
            cfg["static_config"]["inv_workers"] = value;
            if (!confid_::replaceConfigFile(path, cfg.dump())) return false;
            try { ConfigManager bad(path); return false; }
            catch (const confid_::ConfigException &) {}
        }
        cfg["static_config"]["inv_workers"] = 3;
        cfg["static_config"]["inv_timeout_sec"] = 0;
        if (!confid_::replaceConfigFile(path, cfg.dump())) return false;
        try { ConfigManager bad(path); return false; }
        catch (const confid_::ConfigException &) {}
        cfg["static_config"]["inv_timeout_sec"] = 17;
        if (!confid_::replaceConfigFile(path, cfg.dump())) return false;
        ConfigManager live(path);
        auto proposal = json::parse(update('C'));
        proposal["static_config"]["inv_workers"] = 9;
        proposal["static_config"]["inv_timeout_sec"] = 29;
        if (!live.updateConfig(proposal.dump()).has_changes) return false;
        ConfigManager restored(path);
        return restored.getStaticConfig().inv_workers == 3 &&
               restored.getStaticConfig().inv_timeout_sec == 17 &&
               confid_::replaceConfigFile(path, initialConfig().dump());
    }

    bool commandOrder(const std::string &path) {
        using Rules = std::vector<std::string>;
        const std::string first = "9,1#YWJj", second = "2,2#YWI=";
        auto cfg = initialConfig();
        cfg["command_ioc"] = first;
        if (!confid_::replaceConfigFile(path, cfg.dump())) return false;
        ConfigManager live(path);
        if (live.getCommandIoc() != Rules{first}) return false;
        auto proposal = json::parse(update('A'));
        proposal["command_ioc"] = Rules{first, second, first};
        if (!live.updateConfig(proposal.dump()).command_ioc_changed ||
            live.getCommandIoc() != Rules{first, second} ||
            ConfigManager(path).getCommandIoc() != Rules{first, second}) return false;
        proposal["command_ioc"] = Rules{second, first};
        const auto change = live.updateConfig(proposal.dump());
        if (!change.has_changes || !change.command_ioc_changed ||
            json::parse(readFile(path)).at("command_ioc") != proposal["command_ioc"] ||
            ConfigManager(path).getCommandIoc() != Rules{second, first}) return false;
        if (live.updateConfig(proposal.dump()).command_ioc_changed) return false;
        const auto saved = readFile(path);
        proposal["command_ioc"] = json::array({first, 42});
        try {
            live.updateConfig(proposal.dump());
            return false;
        } catch (const confid_::ConfigException &) {}
        if (live.getCommandIoc() != Rules{second, first} || readFile(path) != saved) return false;
        proposal["command_ioc"] = json::array();
        return live.updateConfig(proposal.dump()).command_ioc_changed &&
               ConfigManager(path).getCommandIoc().empty() &&
               confid_::replaceConfigFile(path, initialConfig().dump());
    }

    bool run(const std::string &directory) {
        const auto path = directory + "/config.json";
        std::ofstream stream(path);
        stream << initialConfig().dump();
        stream.close();
        if (!stream || chmod(path.c_str(), 0640) != 0) {
            return false;
        }
        if (!localSettings(path) || !commandOrder(path)) return false;
        ConfigManager manager(path);
        if (manager.getClientVersion() != CLIENT_VERSION || manager.getClientVersion() == "v1") return false;
        const auto first = update('A');
        const auto second = update('B');
        if (!retryAfterShortWrite(manager, path, first) ||
            !concurrentReads(manager, path, first, second) ||
            !intervalUpdates(manager, path, first)) {
            return false;
        }
        auto empty = json::parse(first);
        empty["if_name"] = "";
        if (!manager.updateConfig(empty.dump()).if_name_changed || !manager.getBpfOn() ||
            !manager.getIfName().empty() || !ConfigManager(path).getIfName().empty()) return false;
        empty["if_name"] = "second";
        empty["bpf_on"] = "off";
        if (!manager.updateConfig(empty.dump()).if_name_changed || manager.getBpfOn() ||
            manager.getIfName() != std::unordered_set<std::string>{"second"}) return false;
        empty["if_name"] = "   ";
        if (!manager.updateConfig(empty.dump()).if_name_changed ||
            !manager.getIfName().empty() || !ConfigManager(path).getIfName().empty()) return false;
        const auto original = readFile(path);
        const auto link = directory + "/link";
        if (symlink(path.c_str(), link.c_str()) != 0 ||
            confid_::replaceConfigFile(link, second) || unlink(link.c_str()) != 0 ||
            ::link(path.c_str(), link.c_str()) != 0 ||
            confid_::replaceConfigFile(path, second) || unlink(link.c_str()) != 0) {
            return false;
        }
        return readFile(path) == original && onlyConfig(path);
    }
}

int main() {
    const char *base = std::getenv("TMPDIR");
    std::string directory = std::string(base && *base ? base : "/tmp") + "/bdw-config-XXXXXX";
    bool ok = false;
    if (mkdtemp(directory.data())) {
        try {
            ok = run(directory);
        } catch (...) {
            ok = false;
        }
        std::error_code error;
        std::filesystem::remove_all(directory, error);
        ok = ok && !error;
    }
    std::puts(ok ? "PASS config" : "FAIL config");
    return ok ? 0 : 1;
}
