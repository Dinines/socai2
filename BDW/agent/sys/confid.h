//
// Created by lychee on 25-6-5.
//

#ifndef BDW_HTTP_CONFID_H
#define BDW_HTTP_CONFID_H

#include <stdexcept>
#include <limits>
#include <string>
#include <nlohmann/json.hpp>
#include <vector>
#include <memory>
#include <unordered_set>
#include <shared_mutex>
#include <string>
#include <fstream>
#include <algorithm>
#include <filesystem>
// main.cpp
#include <iostream>
#include <iomanip>
#include <map>
#include <mutex>
#include <sstream>
#include <utility>
#include "atomic_config.h"
#include "interface_names.h"
#include "../config/investigation_defaults.h"
#include "../config/network_defaults.h"
#include "spdlogheader.h"
//class ScheduleTashHttp;

namespace confid_ {
#include "../config/client_version.h"

    class ConfigException : public std::runtime_error {
    public:
        explicit ConfigException(const std::string &msg) : std::runtime_error(msg) {}
    };

// config_manager.h


    using json = nlohmann::json;

    class ConfigManager {
    public:
        std::string working_directory;

//        friend class ScheduleTashHttp;
        struct FileIoc {
            std::string file_name;
            std::string full_path;
            int id;
            std::string md5;

            bool operator==(const FileIoc &other) const {
                return file_name == other.file_name &&
                       full_path == other.full_path &&
                       id == other.id &&
                       md5 == other.md5;
            }
        };

        struct NetIoc {
            std::unordered_set<std::string> black_list_hs_rule;
            std::unordered_set<std::string> white_list_hs_rule;
        };
        struct CommandLineConfig {
            std::unordered_set<std::string> net_ls;
            std::unordered_set<std::string> process_detail;
            std::unordered_set<std::string> process_ls;
            std::unordered_set<std::string> schedule_task_ls;
            std::unordered_set<std::string> service_detail;
            std::unordered_set<std::string> service_ls;
        };

        struct StaticConfig {
            int agent_monitor_freq;
            int bin_validate;
            int cache_sync;
            int file_check_freq;
            std::unordered_set<std::string> file_check_list;
            int file_ioc_detection;
            std::unordered_set<std::string> file_watch_list;
            std::unordered_set<std::string> file_check_extension;

            int host_info;
            int inv_task_freq;
            int inv_workers;
            int inv_timeout_sec;
            int outbound_idle_sec = bdw_config::outbound_idle_sec;
            int license_validate;
            int rules_update;
            int schedule_investigation;
            int traffic_report;

            std::string tostring() const {
                std::ostringstream oss;
                oss << "agent_monitor_freq: " << agent_monitor_freq << "\n"
                    << "bin_validate: " << bin_validate << "\n"
                    << "cache_sync: " << cache_sync << "\n"
                    << "file_check_freq: " << file_check_freq << "\n"
                    << "file_check_list: ";
                for (const auto &item: file_check_list) {
                    oss << item << " ";
                }
                oss << "\nfile_ioc_detection: " << file_ioc_detection << "\n"
                    << "file_watch_list: ";
                for (const auto &item: file_watch_list) {
                    oss << item << " ";
                }
                oss << "\nfile_check_extension: ";
                for (const auto &item: file_check_extension) {
                    oss << item << " ";
                }
                oss << "\nhost_info: " << host_info << "\n"
                    << "inv_task_freq: " << inv_task_freq << "\n"
                    << "license_validate: " << license_validate << "\n"
                    << "rules_update: " << rules_update << "\n"
                    << "schedule_investigation: " << schedule_investigation << "\n"
                    << "traffic_report: " << traffic_report;
                return oss.str();
            }
        };

        struct ConfigUpdateResult {
            bool has_changes = false;
            bool server_addr_changed = false;
            bool bpf_on_changed = false;
            bool netstat_on_changed = false;
            bool if_name_changed = false;
            bool command_ioc_changed = false;
            bool file_ioc_changed = false;
            bool net_ioc_changed = false;
            bool static_config_changed = false;

            std::string toDetailedString() const {
                std::ostringstream oss;
                oss << "Config Update Result:\n"
                    << "  Global Changes: " << (has_changes ? "YES" : "NO") << '\n'
                    << "  server_addr_changed Changed: " << (server_addr_changed ? "YES" : "NO") << '\n'
                    << "  Interface Name Changed: " << (if_name_changed ? "YES" : "NO") << '\n'
                    << "  bpf_on_changed Changed: " << (bpf_on_changed ? "YES" : "NO") << '\n'
                    << " netstat_on_changed Changed: " << (netstat_on_changed ? "YES" : "NO") << '\n'
                    << "  Command IOC Changed: " << (command_ioc_changed ? "YES" : "NO") << '\n'
                    << "  File IOC Changed: " << (file_ioc_changed ? "YES" : "NO") << '\n'
                    << "  Network IOC Changed: " << (net_ioc_changed ? "YES" : "NO") << '\n'
                    << "  Static Config Changed: " << (static_config_changed ? "YES" : "NO");
                return oss.str();
            }
        };

        explicit ConfigManager(const std::string &config_path);

        std::map<int, int> task_map_;

        const std::string &getAgentGuid() const { return agent_guid_; }

        const std::unordered_set<std::string> &getIfName() const { return if_name_; }

        const std::string &getRuleGuid() const { return rule_guid_; }

        const std::string &getRuleVersion() const { return rule_version_; }

        const bool getSslOn() const { return ssl_on_ == "on"; }

        const std::string &getSslKey() const { return ssl_key_; }

        const std::string &getServerAddr() const { return server_addr_; }

        const std::string &getServerAddrSsl() const { return server_addr_ssl_; }

        const std::string &getInvestigationShellAddr() const { return investigation_shell_addr_; }

        const std::string &getDeviceCategory() const { return device_category_; }

        const std::string &getDeployMode() const { return deploy_mode_; }

        const std::string getClientVersion() const {
            return CLIENT_VERSION;
        }

        const std::string &getLicenseGuid() const { return license_guid_; }

        const std::string &getHostStatus() const { return host_status_; }

        const std::string &getRcD() const { return rc_d_; }

        const std::string &getSysModule() const { return sys_module_; }

        const bool getBpfOn() const { return bpf_on_ == "on"; }

        const std::string &getNetSummaryOn() const { return net_summary_on_; }

        const bool getNetstatBashOn() const { return netstat_bash_on_ == "on"; }

        const std::vector<std::string> &getCommandIoc() const { return command_ioc_; }

        const CommandLineConfig &getCommandLineConfig() const { return command_line_config_; }

        const std::vector<FileIoc> &getFileIoc() const { return file_ioc_; }

        const NetIoc &getNetIoc() const { return net_ioc_; }

        const StaticConfig &getStaticConfig() const { return static_config_; }

        ConfigUpdateResult updateConfig(const std::string &new_config_json);

        ConfigManager &operator=(const ConfigManager &other) {
            if (this != &other) {
                config_path_ = other.config_path_;
                working_directory = other.working_directory;
                agent_guid_ = other.agent_guid_;
                if_name_ = other.if_name_;
                rule_guid_ = other.rule_guid_;
                rule_version_ = other.rule_version_;
                ssl_on_ = other.ssl_on_;
                ssl_key_ = other.ssl_key_;
                server_addr_ = other.server_addr_;
                server_addr_ssl_ = other.server_addr_ssl_;
                investigation_shell_addr_ = other.investigation_shell_addr_;
                device_category_ = other.device_category_;
                deploy_mode_ = other.deploy_mode_;
                client_version_ = other.client_version_;
                license_guid_ = other.license_guid_;
                host_status_ = other.host_status_;
                rc_d_ = other.rc_d_;
                max_perc_ = other.max_perc_;
                max_kb_ = other.max_kb_;
                sys_module_ = other.sys_module_;
                kernel_module_reference_sig_key_ = other.kernel_module_reference_sig_key_;
                bpf_on_ = other.bpf_on_;
                net_summary_on_ = other.net_summary_on_;
                netstat_bash_on_ = other.netstat_bash_on_;
                command_ioc_ = other.command_ioc_;
                command_line_config_ = other.command_line_config_;
                file_ioc_ = other.file_ioc_;
                net_ioc_ = other.net_ioc_;
                static_config_ = other.static_config_;
                task_map_ = other.task_map_;
            }
            return *this;
        }

        std::string config_path_;
        std::string agent_guid_;
        std::unordered_set<std::string> if_name_;
        std::string rule_guid_;
        std::string rule_version_;
        std::string ssl_on_;
        std::string ssl_key_;
        std::string server_addr_;
        std::string server_addr_ssl_;
        std::string investigation_shell_addr_;
        std::string device_category_;
        std::string deploy_mode_;
        std::string client_version_;
        std::string license_guid_;
        std::string host_status_;
        std::string rc_d_;
        std::string sys_module_;
        std::string kernel_module_reference_sig_key_;
        std::string bpf_on_;
        std::string net_summary_on_;
        float max_perc_{};
        int max_kb_{};
        std::string netstat_bash_on_;
        std::vector<std::string> command_ioc_;
        CommandLineConfig command_line_config_;
        std::vector<FileIoc> file_ioc_;
        NetIoc net_ioc_;
        StaticConfig static_config_;
    private:
        ConfigManager() = default;
        mutable std::shared_mutex mutex_;

        void loadConfig(const std::string &config_path);

        // The matcher stops on its first hit. Use the set for membership only.
        static std::vector<std::string> commandRules(const json &config) {
            const auto entries = config.find("command_ioc");
            if (entries == config.end()) return {};
            if (entries->is_string()) return {entries->get<std::string>()};
            if (!entries->is_array()) return {};

            std::vector<std::string> ordered;
            std::unordered_set<std::string> seen;
            ordered.reserve(entries->size());
            for (const auto &entry : *entries) {
                const auto &rule = entry.get_ref<const std::string &>();
                if (seen.insert(rule).second) ordered.push_back(rule);
            }
            return ordered;
        }

        void parseConfig(const json &j);

        // Keep startup and downloaded task intervals in sync.
        void refreshIntervals() {
            task_map_[1] = static_config_.cache_sync;
            task_map_[2] = static_config_.rules_update;
            task_map_[3] = static_config_.file_check_freq;
            task_map_[4] = static_config_.schedule_investigation;
            task_map_[5] = static_config_.schedule_investigation;
            task_map_[6] = static_config_.schedule_investigation;
            task_map_[7] = static_config_.schedule_investigation;
            task_map_[8] = static_config_.traffic_report;
            task_map_[9] = static_config_.inv_task_freq;
            task_map_[10] = static_config_.agent_monitor_freq;
        }

        ConfigUpdateResult compareAndUpdate(const json &new_config);

        void saveConfig();


    };

// config_manager.cpp

    ConfigManager::ConfigManager(const std::string &config_path) : config_path_(config_path) {
        loadConfig(config_path);
    }

    void ConfigManager::loadConfig(const std::string &config_path) {
        std::string contents;
        if (!readConfigSnapshot(config_path, contents)) throw ConfigException("Failed to read configuration");
        const json j = json::parse(contents);
        const auto &sc = j.contains("static_config") ? j.at("static_config") : json::object();
        const auto limit = [&sc](const char *name, int fallback, int maximum) {
            if (!sc.contains(name)) return fallback;
            const auto &value = sc.at(name);
            if (!value.is_number_integer() || value < 1 || value > maximum)
                throw ConfigException(std::string("Invalid local setting: ") + name);
            return value.get<int>();
        };
        static_config_.outbound_idle_sec = limit("outbound_idle_sec", bdw_config::outbound_idle_sec, 86400);
        static_config_.inv_workers = limit("inv_workers", bdw_config::inv_workers, 50);
        static_config_.inv_timeout_sec = limit("inv_timeout_sec", bdw_config::inv_timeout_sec,
                                               std::numeric_limits<int>::max() / 1000);
        parseConfig(j);
    }

    void ConfigManager::parseConfig(const json &j) {
        try {
            agent_guid_ = j["agent_guid"].get<std::string>();
            if (j.contains("if_name")) {
                if (j["if_name"].is_array()) {
                    auto if_name_vec = j["if_name"].get<std::vector<std::string>>();
                    if_name_ = std::unordered_set<std::string>(if_name_vec.begin(), if_name_vec.end());
                } else if (j["if_name"].is_string()) {
                    if_name_ = {j["if_name"].get<std::string>()};
                } else {
                    if_name_.clear();
                }
            } else {
                if_name_.clear();
            }
            bdw_config::remove_unspecified_interfaces(if_name_);
            rule_guid_ = j["rule_guid"].get<std::string>();
            rule_version_ = j["rule_version"].get<std::string>();
            auto ssl_on_string = j["ssl_on"].get<std::string>();
//    if(ssl_on_string == "on"){
//        ssl_on_ = true;
//    }else{
//        ssl_on_ = false;
//
//    }
            ssl_on_ = j["ssl_on"].get<std::string>();
            ssl_key_ = j["ssl_key"].get<std::string>();
            server_addr_ = j["server_addr"].get<std::string>();
            server_addr_ssl_ = j["server_addr_ssl"].get<std::string>();
            investigation_shell_addr_ = j["investigation_shell_addr"].get<std::string>();
            device_category_ = j["device_category"].get<std::string>();
            deploy_mode_ = j["deploy_mode"].get<std::string>();
            client_version_ = j["client_version"].get<std::string>();
            license_guid_ = j["license_guid"].get<std::string>();
            host_status_ = j["host_status"].get<std::string>();
            rc_d_ = j["rc_d"].get<std::string>();

            if (j.contains("max_kb")) {
                if (j["max_kb"].is_number()) {
                    max_kb_ = j["max_kb"].get<int>();
                } else if (j["max_kb"].is_string()) {
                    max_kb_ = std::stoi(j["max_kb"].get<std::string>());
                }
            }

            if (j.contains("max_perc")) {
                if (j["max_perc"].is_number()) {
                    max_perc_ = j["max_perc"].get<float>();
                } else if (j["max_perc"].is_string()) {
                    max_perc_ = std::stof(j["max_perc"].get<std::string>());
                }
            }

            sys_module_ = j["sys_module"].get<std::string>();
            // Local trust policy only. Rule downloads must never change this value.
            const auto reference = j.find("kernel_module_reference_sig_key");
            kernel_module_reference_sig_key_ = reference != j.end() && reference->is_string()
                ? reference->get<std::string>() : std::string{};
            bpf_on_ = j["bpf_on"].get<std::string>();
            net_summary_on_ = j["net_summary_on"].get<std::string>();
            netstat_bash_on_ = j["netstat_bash_on"].get<std::string>();
            command_ioc_ = commandRules(j);

            const auto &clc = j.contains("command_line_config") ? j["command_line_config"] : json::object();
            auto parse_set = [](const json &field) -> std::unordered_set<std::string> {
                if (field.is_array()) {
                    auto vec = field.get<std::vector<std::string>>();
                    return std::unordered_set<std::string>(vec.begin(), vec.end());
                } else if (field.is_string()) {
                    return {field.get<std::string>()};
                } else {
                    return {};
                }
            };
            command_line_config_.net_ls = clc.contains("net_ls") ? parse_set(clc["net_ls"])
                                                                 : std::unordered_set<std::string>();
            command_line_config_.process_detail = clc.contains("process_detail") ? parse_set(clc["process_detail"])
                                                                                 : std::unordered_set<std::string>();
            command_line_config_.process_ls = clc.contains("process_ls") ? parse_set(clc["process_ls"])
                                                                         : std::unordered_set<std::string>();
            command_line_config_.schedule_task_ls = clc.contains("schedule_task_ls") ? parse_set(
                    clc["schedule_task_ls"])
                                                                                     : std::unordered_set<std::string>();
            command_line_config_.service_detail = clc.contains("service_detail") ? parse_set(clc["service_detail"])
                                                                                 : std::unordered_set<std::string>();
            command_line_config_.service_ls = clc.contains("service_ls") ? parse_set(clc["service_ls"])
                                                                         : std::unordered_set<std::string>();
            file_ioc_.clear();
            if (j.contains("file_ioc")) {
                for (const auto &item: j["file_ioc"]) {
                    FileIoc f;
                    f.file_name = item["file_name"].get<std::string>();
                    f.full_path = item["full_path"].get<std::string>();
                    f.id = item["id"].get<int>();
                    f.md5 = item["md5"].get<std::string>();
                    file_ioc_.push_back(f);
                }
            }
            const auto &ni = j.contains("net_ioc") ? j["net_ioc"] : json::object();
            net_ioc_.black_list_hs_rule = ni.contains("black_list_hs_rule") ? parse_set(ni["black_list_hs_rule"])
                                                                            : std::unordered_set<std::string>();
            net_ioc_.white_list_hs_rule = ni.contains("white_list_hs_rule") ? parse_set(ni["white_list_hs_rule"])
                                                                            : std::unordered_set<std::string>();
            const auto &sc = j.contains("static_config") ? j["static_config"] : json::object();
            static_config_.agent_monitor_freq = sc.contains("agent_monitor_freq")
                                                ? sc["agent_monitor_freq"].get<int>() : 600;
            static_config_.bin_validate = sc.contains("bin_validate") ? sc["bin_validate"].get<int>()
                                                                      : 600;
            static_config_.cache_sync = sc.contains("cache_sync") ? sc["cache_sync"].get<int>() : 600;
            static_config_.file_check_freq = sc.contains("file_check_freq") ? sc["file_check_freq"].get<int>()
                                                                            : 14400;
            static_config_.file_check_list = sc.contains("file_check_list") ? parse_set(sc["file_check_list"])
                                                                            : std::unordered_set<std::string>();
            static_config_.file_ioc_detection = sc.contains("file_ioc_detection")
                                                ? sc["file_ioc_detection"].get<int>() : 3000;
            static_config_.file_watch_list = sc.contains("file_watch_list") ? parse_set(sc["file_watch_list"])
                                                                            : std::unordered_set<std::string>();
            static_config_.file_check_extension = sc.contains("file_check_extension") ? parse_set(
                    sc["file_check_extension"])
                                                                                      : std::unordered_set<std::string>();
            static_config_.host_info = sc.contains("host_info") ? sc["host_info"].get<int>() : 3000;
            static_config_.inv_task_freq = sc.contains("inv_task_freq") ? sc["inv_task_freq"].get<int>()
                                                                        : 3;
            static_config_.license_validate = sc.contains("license_validate") ? sc["license_validate"].get<int>()
                                                                              : 14400;
            static_config_.rules_update = sc.contains("rules_update") ? sc["rules_update"].get<int>()
                                                                      : 300;
            static_config_.schedule_investigation = sc.contains("schedule_investigation")
                                                    ? sc["schedule_investigation"].get<int>() : 1200;
            static_config_.traffic_report = sc.contains("traffic_report") ? sc["traffic_report"].get<int>()
                                                                          : 60;

            refreshIntervals();
        }
        catch (std::exception const &) {
            logger_daily_console->error("init schedule config failed and exit");
            exit(0);
        }

//        return ;

    }

    ConfigManager::ConfigUpdateResult ConfigManager::compareAndUpdate(const json &new_config) {
        ConfigUpdateResult result;

        std::unordered_set<std::string> new_if_name;
        if (new_config.contains("if_name")) {
            if (new_config["if_name"].is_array()) {
                auto new_if_name_vec = new_config["if_name"].get<std::vector<std::string>>();
                new_if_name = std::unordered_set<std::string>(new_if_name_vec.begin(), new_if_name_vec.end());
            } else if (new_config["if_name"].is_string()) {
                new_if_name = {new_config["if_name"].get<std::string>()};
            }
        }
        // An explicitly empty selection stops capture. Never pick a default.
        bdw_config::remove_unspecified_interfaces(new_if_name);
        if (new_if_name != if_name_) {
            if_name_ = new_if_name;
            result.if_name_changed = true;
            result.has_changes = true;
        }

        if (new_config.contains("bpf_on")) {
            std::string new_bpf_on;
            if (new_config["bpf_on"].is_string()) {
                new_bpf_on = new_config["bpf_on"].get<std::string>();
            }
            if (new_bpf_on != bpf_on_) {
                bpf_on_ = new_bpf_on;
                result.has_changes = true;
                result.bpf_on_changed = true;
            }
        }
        if (new_config.contains("netstat_bash_on")) {
            std::string new_netstat_bash_on;
            if (new_config["netstat_bash_on"].is_string()) {
                new_netstat_bash_on = new_config["netstat_bash_on"].get<std::string>();
            }
            if (new_netstat_bash_on != netstat_bash_on_) {
                netstat_bash_on_ = new_netstat_bash_on;
                result.has_changes = true;
                result.netstat_on_changed = true;

            }
        }
        if (new_config.contains("rc_d")) {
            std::string new_rc_d;
            if (new_config["rc_d"].is_string()) {
                new_rc_d = new_config["rc_d"].get<std::string>();
            }
            if (new_rc_d != rc_d_) {
                rc_d_ = new_rc_d;
                result.has_changes = true;
//                result.bpf_on_changed = true;
            }
        }
        if (new_config.contains("max_kb")) {
            int new_mac_kb = max_kb_;
            if (new_config["max_kb"].is_number()) {
                new_mac_kb = new_config["max_kb"].get<int>();
            } else if (new_config["max_kb"].is_string()) {
                new_mac_kb = std::stoi(new_config["max_kb"].get<std::string>());
            }
//            if (new_config["mac_kb"].is_string()) {
//                new_rc_d = new_config["mac_kb"].get<std::string>();
//            }
            if (new_mac_kb != max_kb_) {
                max_kb_ = new_mac_kb;
                result.has_changes = true;
//                result.bpf_on_changed = true;
            }
        }
        if (new_config.contains("max_perc")) {
            float new_mac_perc = max_perc_;
            if (new_config["max_perc"].is_number()) {
                new_mac_perc = new_config["max_perc"].get<float>();
            } else if (new_config["max_perc"].is_string()) {
                new_mac_perc = std::stof(new_config["max_perc"].get<std::string>());
            }
//            if (new_config["mac_kb"].is_string()) {
//                new_rc_d = new_config["mac_kb"].get<std::string>();
//            }
            if (new_mac_perc != max_perc_) {
                max_perc_ = new_mac_perc;
                result.has_changes = true;
//                result.bpf_on_changed = true;
            }
        }
        if (new_config.contains("sys_module")) {
            std::string new_sys_module;
            if (new_config["sys_module"].is_string()) {
                new_sys_module = new_config["sys_module"].get<std::string>();
            }
            if (new_sys_module != sys_module_) {
                sys_module_ = new_sys_module;
                result.has_changes = true;
//                result.bpf_on_changed = true;
            }
        }
        if (new_config.contains("server_addr")) {
            std::string new_server_addr;
            if (new_config["server_addr"].is_string()) {
                new_server_addr = new_config["server_addr"].get<std::string>();
            }
            if (new_server_addr != server_addr_) {
                server_addr_ = new_server_addr;
                result.has_changes = true;
                result.server_addr_changed = true;
//                result.bpf_on_changed = true;
            }
        }
        if (new_config.contains("server_addr_ssl")) {
            std::string new_server_addr_ssl;
            if (new_config["server_addr_ssl"].is_string()) {
                new_server_addr_ssl = new_config["server_addr_ssl"].get<std::string>();
            }
            if (new_server_addr_ssl != server_addr_ssl_) {
                server_addr_ssl_ = new_server_addr_ssl;
                result.has_changes = true;
                result.server_addr_changed = true;

//                result.bpf_on_changed = true;
            }
        }
        auto new_command_ioc = commandRules(new_config);
        if (new_command_ioc != command_ioc_) {
            command_ioc_ = std::move(new_command_ioc);
            result.command_ioc_changed = true;
            result.has_changes = true;
        }
        std::vector<FileIoc> new_file_ioc;
        if (new_config.contains("file_ioc")) {
            for (const auto &item: new_config["file_ioc"]) {
                FileIoc f;
                f.file_name = item.at("file_name").get<std::string>();
                f.full_path = item.at("full_path").get<std::string>();
                f.id = item.at("id").get<int>();
                f.md5 = item.at("md5").get<std::string>();
                new_file_ioc.push_back(f);
            }
        }
        if (new_file_ioc != file_ioc_) {
            file_ioc_ = new_file_ioc;
            result.file_ioc_changed = true;
            result.has_changes = true;
        }
        const auto &new_net_ioc = new_config.contains("net_ioc") ? new_config["net_ioc"] : json::object();
        std::unordered_set<std::string> new_black_list, new_white_list;
        if (new_net_ioc.contains("black_list_hs_rule")) {
            if (new_net_ioc["black_list_hs_rule"].is_array()) {
                auto new_black_list_vec = new_net_ioc["black_list_hs_rule"].get<std::vector<std::string>>();
                new_black_list = std::unordered_set<std::string>(new_black_list_vec.begin(), new_black_list_vec.end());
            } else if (new_net_ioc["black_list_hs_rule"].is_string()) {
                new_black_list = {new_net_ioc["black_list_hs_rule"].get<std::string>()};
            }
        }
        if (new_net_ioc.contains("white_list_hs_rule")) {
            if (new_net_ioc["white_list_hs_rule"].is_array()) {
                auto new_white_list_vec = new_net_ioc["white_list_hs_rule"].get<std::vector<std::string>>();
                new_white_list = std::unordered_set<std::string>(new_white_list_vec.begin(), new_white_list_vec.end());
            } else if (new_net_ioc["white_list_hs_rule"].is_string()) {
                new_white_list = {new_net_ioc["white_list_hs_rule"].get<std::string>()};
            }
        }
        if (new_black_list != net_ioc_.black_list_hs_rule || new_white_list != net_ioc_.white_list_hs_rule) {
            net_ioc_.black_list_hs_rule = new_black_list;
            net_ioc_.white_list_hs_rule = new_white_list;
            result.net_ioc_changed = true;
            result.has_changes = true;
        }
        const auto &new_static_config = new_config.contains("static_config") ? new_config["static_config"] : new_config;
        // The service sends seconds. Legacy responses may omit these fields.
        auto applyInterval = [&](const char *key, int &target) {
            const auto field = new_static_config.find(key);
            if (field == new_static_config.end()) return;
            if (!field->is_number_integer() ||
                (!field->is_number_unsigned() && field->get<std::int64_t>() < 0) ||
                field->get<std::uint64_t>() > std::numeric_limits<int>::max()) {
                throw ConfigException("Invalid schedule interval");
            }
            const int value = field->get<int>();
            if (target != value) {
                target = value;
                result.static_config_changed = true;
                result.has_changes = true;
            }
        };
        applyInterval("rule_update", static_config_.rules_update);
        applyInterval("file_check_freq", static_config_.file_check_freq);
        applyInterval("schedule_investigation", static_config_.schedule_investigation);
        if (result.static_config_changed) refreshIntervals();

        std::unordered_set<std::string> new_file_check_list, new_file_watch_list, new_file_check_extension;
        if (new_static_config.contains("file_check_list")) {
            if (new_static_config["file_check_list"].is_array()) {
                auto new_file_check_list_vec = new_static_config["file_check_list"].get<std::vector<std::string>>();
                new_file_check_list = std::unordered_set<std::string>(new_file_check_list_vec.begin(),
                                                                      new_file_check_list_vec.end());
            } else if (new_static_config["file_check_list"].is_string()) {
                new_file_check_list = {new_static_config["file_check_list"].get<std::string>()};
            }
        }
        if (new_static_config.contains("file_watch_list")) {
            if (new_static_config["file_watch_list"].is_array()) {
                auto new_file_watch_list_vec = new_static_config["file_watch_list"].get<std::vector<std::string>>();
                new_file_watch_list = std::unordered_set<std::string>(new_file_watch_list_vec.begin(),
                                                                      new_file_watch_list_vec.end());
            } else if (new_static_config["file_watch_list"].is_string()) {
                new_file_watch_list = {new_static_config["file_watch_list"].get<std::string>()};
            }
        }
        if (new_static_config.contains("file_check_extension")) {
            if (new_static_config["file_check_extension"].is_array()) {
                auto new_file_check_extension_vec = new_static_config["file_check_extension"].get<std::vector<std::string>>();
                new_file_check_extension = std::unordered_set<std::string>(new_file_check_extension_vec.begin(),
                                                                           new_file_check_extension_vec.end());
            } else if (new_static_config["file_check_extension"].is_string()) {
                new_file_check_extension = {new_static_config["file_check_extension"].get<std::string>()};
            }
        }
        if (new_file_check_list != static_config_.file_check_list ||
            new_file_watch_list != static_config_.file_watch_list ||
            new_file_check_extension != static_config_.file_check_extension) {
            static_config_.file_check_list = new_file_check_list;
            static_config_.file_watch_list = new_file_watch_list;
            static_config_.file_check_extension = new_file_check_extension;
            result.static_config_changed = true;
            result.has_changes = true;
        }
        return result;
    }

    ConfigManager::ConfigUpdateResult ConfigManager::updateConfig(const std::string &new_config_json) {
        std::unique_lock lock(mutex_);
        try {
            const json new_config = json::parse(new_config_json);
            ConfigManager candidate;
            candidate = *this;
            const auto result = candidate.compareAndUpdate(new_config);
            if (!result.has_changes) {
                return result;
            }

            candidate.saveConfig();
            // Commit only the fields changed by compareAndUpdate, without allocating.
            using std::swap;
            swap(if_name_, candidate.if_name_);
            swap(bpf_on_, candidate.bpf_on_);
            swap(netstat_bash_on_, candidate.netstat_bash_on_);
            swap(rc_d_, candidate.rc_d_);
            swap(max_kb_, candidate.max_kb_);
            swap(max_perc_, candidate.max_perc_);
            swap(sys_module_, candidate.sys_module_);
            swap(server_addr_, candidate.server_addr_);
            swap(server_addr_ssl_, candidate.server_addr_ssl_);
            swap(command_ioc_, candidate.command_ioc_);
            swap(file_ioc_, candidate.file_ioc_);
            swap(net_ioc_, candidate.net_ioc_);
            swap(static_config_, candidate.static_config_);
            swap(task_map_, candidate.task_map_);
            return result;
        }
        catch (const ConfigException &) {
            throw;
        }
        catch (const std::exception &) {
            throw ConfigException("Failed to update config");
        }
    }

    void ConfigManager::saveConfig() {
        json j;
        j["agent_guid"] = agent_guid_;
        j["if_name"] = std::vector<std::string>(if_name_.begin(), if_name_.end());
        j["rule_guid"] = rule_guid_;
        j["rule_version"] = rule_version_;
//    if(ssl_on_){
//        j["ssl_on"]
//    }
        j["ssl_on"] = ssl_on_;
        j["ssl_key"] = ssl_key_;
        j["server_addr"] = server_addr_;
        j["server_addr_ssl"] = server_addr_ssl_;
        j["investigation_shell_addr"] = investigation_shell_addr_;
        j["device_category"] = device_category_;
        j["deploy_mode"] = deploy_mode_;
        j["client_version"] = getClientVersion();
        j["license_guid"] = license_guid_;
        j["host_status"] = host_status_;
        j["rc_d"] = rc_d_;
        j["max_perc"] = std::to_string(max_perc_);
        j["max_kb"] = max_kb_;
        j["sys_module"] = sys_module_;
        if (!kernel_module_reference_sig_key_.empty())
            j["kernel_module_reference_sig_key"] = kernel_module_reference_sig_key_;
        j["bpf_on"] = bpf_on_;
        j["net_summary_on"] = net_summary_on_;
        j["netstat_bash_on"] = netstat_bash_on_;
        j["command_ioc"] = command_ioc_;
        json clc;
        clc["net_ls"] = std::vector<std::string>(command_line_config_.net_ls.begin(),
                                                 command_line_config_.net_ls.end());
        clc["process_detail"] = std::vector<std::string>(command_line_config_.process_detail.begin(),
                                                         command_line_config_.process_detail.end());
        clc["process_ls"] = std::vector<std::string>(command_line_config_.process_ls.begin(),
                                                     command_line_config_.process_ls.end());
        clc["schedule_task_ls"] = std::vector<std::string>(command_line_config_.schedule_task_ls.begin(),
                                                           command_line_config_.schedule_task_ls.end());
        clc["service_detail"] = std::vector<std::string>(command_line_config_.service_detail.begin(),
                                                         command_line_config_.service_detail.end());
        clc["service_ls"] = std::vector<std::string>(command_line_config_.service_ls.begin(),
                                                     command_line_config_.service_ls.end());
        j["command_line_config"] = clc;
        json file_ioc_array = json::array();
        for (const auto &item: file_ioc_) {
            json f;
            f["file_name"] = item.file_name;
            f["full_path"] = item.full_path;
            f["id"] = item.id;
            f["md5"] = item.md5;
            file_ioc_array.push_back(f);
        }
        j["file_ioc"] = file_ioc_array;
        json net_ioc;
        net_ioc["black_list_hs_rule"] = std::vector<std::string>(net_ioc_.black_list_hs_rule.begin(),
                                                                 net_ioc_.black_list_hs_rule.end());
        net_ioc["white_list_hs_rule"] = std::vector<std::string>(net_ioc_.white_list_hs_rule.begin(),
                                                                 net_ioc_.white_list_hs_rule.end());
        j["net_ioc"] = net_ioc;
        json sc;
        sc["agent_monitor_freq"] = static_config_.agent_monitor_freq;
        sc["bin_validate"] = static_config_.bin_validate;
        sc["cache_sync"] = static_config_.cache_sync;
        sc["file_check_freq"] = static_config_.file_check_freq;
        sc["file_check_list"] = std::vector<std::string>(static_config_.file_check_list.begin(),
                                                         static_config_.file_check_list.end());
        sc["file_ioc_detection"] = static_config_.file_ioc_detection;
        sc["file_watch_list"] = std::vector<std::string>(static_config_.file_watch_list.begin(),
                                                         static_config_.file_watch_list.end());
        sc["file_check_extension"] = std::vector<std::string>(static_config_.file_check_extension.begin(),
                                                              static_config_.file_check_extension.end());
        sc["host_info"] = static_config_.host_info;
        sc["inv_task_freq"] = static_config_.inv_task_freq;
        sc["inv_workers"] = static_config_.inv_workers;
        sc["inv_timeout_sec"] = static_config_.inv_timeout_sec;
        sc["outbound_idle_sec"] = static_config_.outbound_idle_sec;
        sc["license_validate"] = static_config_.license_validate;
        sc["rules_update"] = static_config_.rules_update;
        sc["schedule_investigation"] = static_config_.schedule_investigation;
        sc["traffic_report"] = static_config_.traffic_report;
        j["static_config"] = sc;
        if (!replaceConfigFile(config_path_, j.dump(4))) {
            throw ConfigException("Failed to replace config file");
        }
    }


    void printConfig(const ConfigManager &config) {
        std::cout << "Current Configuration:" << std::endl;
        std::cout << "-------------------" << std::endl;
        std::cout << "Agent GUID: " << config.getAgentGuid() << std::endl;
        std::cout << "Agent BpfOn: " << config.getBpfOn() << std::endl;
        std::cout << "Agent maxKB: " << config.max_kb_ << std::endl;
        std::cout << "Agent maxPerc: " << config.max_perc_ << std::endl;

        std::cout << "Agent getNetstatBashOn: " << config.getNetstatBashOn() << std::endl;
        std::cout << "Agent cache sync: " << config.getStaticConfig().tostring() << std::endl;

        std::cout << "Interface Names: ";
        for (const auto &if_name: config.getIfName()) {
            std::cout << if_name << " ";
        }
        std::cout << std::endl;
        std::cout << "\nCommand IOC:" << std::endl;
        for (const auto &cmd: config.getCommandIoc()) {
            std::cout << "- " << cmd << std::endl;
        }
        std::cout << "\nFile IOC:" << std::endl;
        for (const auto &file: config.getFileIoc()) {
            std::cout << "- " << file.file_name << " (ID: " << file.id << ")" << std::endl;
        }
        std::cout << "\nNetwork IOC:" << std::endl;
        std::cout << "Black List Rules:" << std::endl;
        for (const auto &rule: config.getNetIoc().black_list_hs_rule) {
            std::cout << "- " << rule << std::endl;
        }
        std::cout << "White List Rules:" << std::endl;
        for (const auto &rule: config.getNetIoc().white_list_hs_rule) {
            std::cout << "- " << rule << std::endl;
        }
        std::cout << "\nStatic Configuration:" << std::endl;
        std::cout << "File Check List:" << std::endl;
        for (const auto &path: config.getStaticConfig().file_check_list) {
            std::cout << "- " << path << std::endl;
        }
        std::cout << "File Watch List:" << std::endl;
        for (const auto &path: config.getStaticConfig().file_watch_list) {
            std::cout << "- " << path << std::endl;
        }
        std::cout << "File check extension List:" << std::endl;
        for (const auto &path: config.getStaticConfig().file_check_extension) {
            std::cout << "- " << path << std::endl;
        }
    }
}
#endif //BDW_HTTP_CONFID_H
