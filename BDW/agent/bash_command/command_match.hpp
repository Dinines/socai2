#pragma once

#include <optional>
#include <string>
#include <vector>
#include <string_view>
#include <algorithm>
#include <cctype>
#include "http_stru.h"
#include "ds_command_parse.h"
#include "re2match.h"

namespace bdw_commands {
using Args = std::vector<std::string>;

inline Args split_exec(const char* data, size_t length) {
    Args args;
    if (!data || !length || length > 4096 || data[length-1]) return args;
    std::string_view remaining(data, length);
    while (!remaining.empty()) {
        auto end = remaining.find('\0');
        if (end == std::string_view::npos || args.size() >= 256) return {};
        args.emplace_back(remaining.substr(0, end));
        remaining.remove_prefix(end+1);
    }
    if (args.front().empty()) return {};
    return args;
}

// Bound the encoded command and IOC columns and never split a UTF-8 character.
// Replace invalid bytes rather than throwing in the producer or HTTP sender.
inline std::string display(const std::string& text, size_t limit) {
    using json = nlohmann::json;
    std::string clean = json::parse(json(text).dump(-1, ' ', false,
                                 json::error_handler_t::replace)).get<std::string>();
    if (clean.size() <= limit) return clean;
    size_t n = limit-3;
    while (n && (static_cast<unsigned char>(clean[n]) & 0xc0) == 0x80) --n;
    return clean.substr(0, n) + "...";
}

} // namespace bdw_commands
#include "arguments.hpp"
namespace bdw_commands {

// Use the executable's kernel basename, retaining recognised alternatives
// (e.g. the distribution's awk provider). Never treat arbitrary argv[0] as
// the executable. The fallback is needed for kernels missing image metadata.
inline std::string program_name(const std::string& image, const std::string& invoked) {
    const auto base=command_ds::get_basename(invoked);
    if (image.empty()) return base;
    if (image=="mawk" || image=="gawk" || image=="nawk") return "awk";
    if (image=="busybox" || image=="toybox") return base;
    if (image=="nc.openbsd" || image=="nc.traditional" || image=="ncat")
        return "nc";
    // Only normalise a suffix consisting of numeric version components.
    // Do not infer the image from untrusted words in argv.
    auto versioned=[&](const std::string& prefix) {
        if (image.size()<=prefix.size() || image.compare(0,prefix.size(),prefix)!=0)
            return false;
        bool digit=false;
        for (auto p=prefix.size();p<image.size();++p) {
            char c=image[p];
            if (c>='0' && c<='9') digit=true;
            else if (c=='.' && digit) digit=false;
            else return false;
        }
        return digit;
    };
    if (image=="python3" || versioned("python3."))
        return base=="python" ? "python" : "python3";
    for (const auto* p:{"php","ruby","lua","perl","python"})
        if (versioned(p)) return p;
    return image;
}

inline std::string exec_subject(const Args& args) {
    std::string result;
    for (size_t i=0;i<args.size();++i) {
        if (i) result+=' ';
        // Whitespace/separators inside an argument are data, not argv
        // boundaries. Keep the unmodified text for ordinary custom rules.
        for (unsigned char c:args[i])
            result+=std::isspace(c) || c==';' || c=='|' || c=='&' ? '\x1f' : c;
    }
    return result;
}

// A single immutable rule snapshot covers the special-case allowlist and the
// ordinary first-match path. Never parse space-joined argv as shell syntax.
inline std::optional<bdw_http::AlertReport> match(
        const re2match::Snapshot& rules,const Args& args,const std::string* history=nullptr,
        bool* wrapper=nullptr, const std::string& image={}) {
    if (wrapper) *wrapper=false;
    if (args.empty()) return {};
    auto effective=args;
    if (!history) effective.front()=program_name(image,args.front());
    const auto action=analyze(effective);
    bdw_http::AlertReport report{};
    report.detection_source=bdw_http::DetectionSource::RealTimeCommand;
    std::string id;
    if (action.is_sensitive && !action.ips.empty()) {
        if (rules.checkCommandWhiteIp(action.ips.front(), id)) return {};
        const auto file=action.filenames.empty()?std::string{}:action.filenames.back();
        report.file_name=display(file,255);
        report.folder_path=report.file_name;
        report.dst_addr=action.ips.front();
        report.alert_level="compromised";
        report.alert_template_category=bdw_http::AlertTemplate::RemoteResourceGet;
    } else {
        std::string line;
        if (!history) {
            for (size_t i=0; i<args.size(); ++i) {
                if (i) line+=' ';
                line+=args[i];
            }
        }
        int level=0;
        bool generic=false;
        if (history) {
            if (!rules.checkCommandIOC(*history,level,id)) return {};
        } else {
            if (!rules.checkExecIOC(line,exec_subject(effective),level,id,generic)) return {};
            if (wrapper) *wrapper=generic &&
                (effective[0]=="bash" || effective[0]=="zsh");
        }
        report.alert_template_category=bdw_http::AlertTemplate::IOCsCommand;
        report.alert_level=level==1?"compromised":"watching";
    }
    report.rule_id=id;
    report.timestamp=common_func::now();
    if (history && !needs_redaction(args)) {
        report.process_name=display(action.is_sensitive && !action.ips.empty()
                                      ?common_func::lstrip(*history):*history,1024);
    } else {
        if (effective.front()==command_ds::get_basename(args.front()))
            effective.front()=args.front();
        report.process_name=evidence(effective);
    }
    return report;
}
} // namespace bdw_commands
