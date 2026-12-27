#include "../include/re2match.h"
#include "../../sys/interface_names.h"
#include "../../sys/config_snapshot.h"

#include <algorithm>
#include <atomic>
#include <charconv>
#include <cstdint>
#include <cmath>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <string_view>

#include "base64.h"

namespace {

using Json = nlohmann::json;

std::vector<std::string> read_list(const Json &field, bool download) {
    // 本地旧配置允许单条字符串，下载协议只接受数组。
    if (!download && field.is_string()) {
        return {field.get<std::string>()};
    }
    if (!field.is_array()) {
        throw std::invalid_argument("expected rule array");
    }
    return field.get<std::vector<std::string>>();
}

int read_integer(const Json &field) {
    if (!field.is_number_integer()) {
        throw std::invalid_argument("expected integer");
    }
    if (field.is_number_unsigned() && field.get<std::uint64_t>() > std::numeric_limits<int>::max()) {
        throw std::invalid_argument("integer out of range");
    }
    const auto value = field.get<std::int64_t>();
    if (value < std::numeric_limits<int>::min() || value > std::numeric_limits<int>::max()) {
        throw std::invalid_argument("integer out of range");
    }
    return static_cast<int>(value);
}

std::unique_ptr<const re2::RE2> compile_regex(const std::string &pattern) {
    re2::RE2::Options options;
    options.set_log_errors(false);
    auto regex = std::make_unique<const re2::RE2>(pattern, options);
    if (!regex->ok()) {
        throw std::invalid_argument("invalid regular expression");
    }
    return regex;
}

// Only whole octets and the whole port may be wildcards. Other patterns
// still compile normally, but may depend on the rest of the input line.
bool simple_field(std::string_view field, unsigned limit) {
    if (field == "*") return true;
    if (field.empty()) return false;
    unsigned value = 0;
    const auto end = field.data() + field.size();
    const auto parsed = std::from_chars(field.data(), end, value);
    return parsed.ec == std::errc{} && parsed.ptr == end && value <= limit;
}

bool simple_endpoint(std::string_view ip, std::string_view port) {
    for (int i = 0; i < 3; ++i) {
        const auto dot = ip.find('.');
        if (dot == std::string_view::npos || !simple_field(ip.substr(0, dot), 255)) return false;
        ip.remove_prefix(dot + 1);
    }
    return simple_field(ip, 255) && simple_field(port, 65535);
}

std::string ip_pattern(const std::string &ip) {
    std::string pattern;
    for (char ch : ip) {
        if (ch == '*') {
            pattern += R"(\d+)";
        } else if (ch == '.') {
            pattern += R"(\.)";
        } else {
            pattern += ch;
        }
    }
    return pattern;
}

// /proc supplies argv with separators rendered as spaces. A plain process
// name may match argv[0]'s basename only. A path must match all of argv[0].
// Keep the historical whole-text matching for explicit patterns and commands.
std::string process_pattern(const std::string &value, bool whitelist) {
    if (whitelist && !value.empty() &&
        value.find_first_of("\\^$|()[]{}*?+ \t\r\n") == std::string::npos) {
        std::string pattern;
        if (value.find('/') == std::string::npos) pattern = R"((?:[^\s]*/)?)";
        return pattern + re2::RE2::QuoteMeta(value) + R"((?:\s.*)?)";
    }
    std::string pattern;
    for (char c : value) {
        if (c == '*') pattern += ".*";
        else pattern += c;
    }
    return pattern;
}

std::string decode_command(const std::string &encoded) {
    const auto pattern = base64_decode(encoded);
    if (pattern.empty()) {
        throw std::invalid_argument("empty command pattern");
    }
    // 原解码器兼容 URL 安全字符和省略填充，回编码检查可拒绝被忽略的坏尾部。
    const bool url = encoded.find_first_of("-_.") != std::string::npos;
    auto canonical = base64_encode(pattern, url);
    if (encoded.size() % 4 != 0) {
        canonical.resize(canonical.find_last_not_of("=.") + 1);
    }
    if (canonical != encoded) {
        throw std::invalid_argument("invalid command encoding");
    }
    return pattern;
}

} // namespace

re2match &re2match::instance() {
    static re2match instance;
    return instance;
}

std::shared_ptr<const re2match::Snapshot> re2match::snapshot() const noexcept {
    return std::atomic_load(&current_);
}

bool re2match::reload_rules(const std::string &path) noexcept {
    try {
        std::lock_guard<std::mutex> lock(writer_);
        std::string content;
        if (!confid_::readConfigSnapshot(path, content)) return false;
        if (content == last_content_) {
            return true;
        }

        auto next = compile(Json::parse(content), false);
        last_content_.swap(content);
        std::atomic_store(&current_, std::move(next));
        return true;
    } catch (...) {
        return false;
    }
}

bool re2match::validate_download(const Json &body, const std::string &expected_query) noexcept {
    try {
        if (expected_query.find_first_not_of(" \t\r\n") == std::string::npos ||
            body.at("query_guid") != expected_query ||
            (body.contains("code") && read_integer(body.at("code")) != 0) ||
            !body.at("if_name").is_string()) {
            return false;
        }
        // Remote file lists are always at the top level. Never let an extra local
        // configuration section override the exact lists we have just validated.
        if (body.contains("static_config")) return false;
        for (auto key : {"bpf_on", "netstat_bash_on", "rc_d", "sys_module",
                         "server_addr", "server_addr_ssl"}) {
            if (body.contains(key) && !body.at(key).is_string()) return false;
        }
        if (body.contains("max_kb")) read_integer(body.at("max_kb"));
        if (body.contains("max_perc")) {
            const auto value = body.at("max_perc").get<std::string>();
            std::size_t consumed = 0;
            if (!std::isfinite(std::stof(value, &consumed)) || consumed != value.size()) {
                return false;
            }
        }
        return static_cast<bool>(compile(body, true));
    } catch (...) {
        return false;
    }
}

std::shared_ptr<const re2match::Snapshot> re2match::compile(const Json &config, bool download) {
    auto next = std::make_shared<Snapshot>();
    const auto &network = config.at("net_ioc");
    next->load_network(read_list(network.at("black_list_hs_rule"), download), false);
    next->load_network(read_list(network.at("white_list_hs_rule"), download), true);

    for (const auto &line : read_list(config.at("command_ioc"), download)) {
        const auto comma = line.find(',');
        if (comma == std::string::npos || comma == 0 || line.size() - comma < 4 ||
            (line[comma + 1] != '0' && line[comma + 1] != '1') || line[comma + 2] != '#') {
            throw std::invalid_argument("invalid command rule");
        }
        const auto pattern = decode_command(line.substr(comma + 3));
        next->commands.push_back({line.substr(0, comma), line[comma + 1] - '0', compile_regex(pattern)});
    }

    const auto &files = config.at("file_ioc");
    if (!files.is_array()) {
        throw std::invalid_argument("expected file array");
    }
    for (const auto &item : files) {
        if (download || item.contains("id")) {
            read_integer(item.at("id"));
        }
        auto name = item.at("file_name").get<std::string>();
        auto md5 = download ? item.at("md5").get<std::string>() : item.value("md5", std::string{});
        auto path = download ? item.at("full_path").get<std::string>() : item.value("full_path", std::string{});
        next->files.emplace_back(std::move(name), std::move(md5), std::move(path));
    }

    const auto &settings = download ? config : config.at("static_config");
    next->prefixes = read_list(settings.at("file_check_list"), download);
    const auto watch = read_list(settings.at("file_watch_list"), download);
    next->prefixes.insert(next->prefixes.end(), watch.begin(), watch.end());
    next->file_watch_list.insert(watch.begin(), watch.end());
    // Older local files lack the inotify extension list. It is required on the wire.
    if (download || settings.contains("file_check_extension")) {
        const auto extensions = read_list(settings.at("file_check_extension"), download);
        next->file_check_extension.insert(extensions.begin(), extensions.end());
    }
    const auto enabled = [&](const char *key) {
        if (!config.contains(key)) return false;
        const auto &value = config.at(key).get_ref<const std::string &>();
        if (download && value != "on" && value != "off") {
            throw std::invalid_argument("invalid capture setting");
        }
        return value == "on";
    };
    next->bpf_on = enabled("bpf_on");
    next->netstat_bash_on = enabled("netstat_bash_on");
    if (!download) {
        if (settings.contains("outbound_idle_sec")) {
            const int idle = read_integer(settings.at("outbound_idle_sec"));
            if (idle < 1 || idle > 86400) {
                throw std::invalid_argument("outbound_idle_sec out of range");
            }
            next->outbound_idle_sec = static_cast<unsigned>(idle);
        }
        if (config.contains("if_name") && !config.at("if_name").is_null()) {
            const auto interfaces = read_list(config.at("if_name"), false);
            next->if_name.insert(interfaces.begin(), interfaces.end());
            bdw_config::remove_unspecified_interfaces(next->if_name);
        }
        next->file_ioc_freq = read_integer(settings.at("file_ioc_detection"));
        if (next->file_ioc_freq < 0) {
            throw std::invalid_argument("negative file interval");
        }
    }
    return next;
}

void re2match::Snapshot::load_network(const std::vector<std::string> &lines, bool white) {
    auto &rules = white ? net_white : net_black;
    for (const auto &line : lines) {
        const auto comma = line.find(',');
        if (comma == std::string::npos || comma == 0) {
            throw std::invalid_argument("invalid network rule id");
        }
        const auto colon = line.find(':', comma + 1);
        const auto separator = line.find('_', comma + 1);
        if (colon == std::string::npos || colon == comma + 1 ||
            separator == std::string::npos || separator <= colon + 1) {
            throw std::invalid_argument("invalid network rule");
        }
        const auto address = line.substr(comma + 1, colon - comma - 1);
        const auto ip = ip_pattern(address);
        const auto port = line.substr(colon + 1, separator - colon - 1);
        std::string pattern = "^" + ip + ":" + (port == "*" ? R"(\d+)" : port) + "_";
        const auto process = line.substr(separator + 1);
        const bool endpoint_only = process == "*" && simple_endpoint(address, port);
        pattern += process_pattern(process, white);
        const auto id = line.substr(0, comma);
        rules.push_back({id, 1, compile_regex(pattern + "$"),
                         white && !process.empty() && process != "*", endpoint_only});
        if (white) {
            has_endpoint_white |= endpoint_only;
            command_white_ip.push_back({id, 1, compile_regex("^" + ip + "$")});
        } else {
            all_black_endpoint_only &= endpoint_only;
        }
    }
}

bool re2match::Snapshot::matches(const std::vector<Rule> &rules, const std::string &input) {
    return std::any_of(rules.begin(), rules.end(), [&](const Rule &rule) {
        return re2::RE2::FullMatch(input, *rule.regex);
    });
}

bool re2match::Snapshot::checkNetBlack(const std::string &input) const {
    return matches(net_black, input);
}

bool re2match::Snapshot::allows_without_owner(const std::string &dst, uint32_t port) const {
    if (!has_endpoint_white || !all_black_endpoint_only || port > 65535) return false;
    const auto input = dst + ":" + std::to_string(port) + "_unk";
    return std::any_of(net_white.begin(), net_white.end(), [&](const Rule &rule) {
        return rule.endpoint_only && re2::RE2::FullMatch(input, *rule.regex);
    }) && !checkNetBlack(input);
}

bool re2match::Snapshot::checkNetWhite(const std::string &input) const {
    const auto separator = input.find('_');
    const bool unknown = separator == std::string::npos || separator + 1 == input.size() ||
                         input.compare(separator + 1, std::string::npos, "unk") == 0;
    return std::any_of(net_white.begin(), net_white.end(), [&](const Rule &rule) {
        return !(unknown && rule.needs_process) && re2::RE2::FullMatch(input, *rule.regex);
    });
}

bool re2match::Snapshot::checkCommandWhiteIp(const std::string &input, std::string &rule_id) const {
    for (const auto &rule : command_white_ip) {
        if (re2::RE2::FullMatch(input, *rule.regex)) {
            rule_id = rule.id;
            return true;
        }
    }
    return false;
}

bool re2match::Snapshot::checkCommandIOC(const std::string &input, int &level, std::string &rule_id) const {
    for (const auto &rule : commands) {
        if (re2::RE2::PartialMatch(input, *rule.regex)) {
            level = rule.level;
            rule_id = rule.id;
            return true;
        }
    }
    return false;
}
