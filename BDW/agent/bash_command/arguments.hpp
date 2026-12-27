#pragma once

// Included after Args, display() and ds_command_parse.h.  Keep the rule input
// separate from the string and file name that may leave this process.
#include <algorithm>
#include <cctype>
#include <initializer_list>
#include <string>
#include <string_view>
#include <utility>

namespace bdw_commands {
namespace argument_detail {
using View = std::string_view;
enum class Kind { plain, operand, target, output, confidential, script };
struct Option {
    Kind kind;
    size_t value; // npos means the value is in the following argv element
};

inline bool one_of(View key, std::initializer_list<View> choices) {
    return std::find(choices.begin(), choices.end(), key) != choices.end();
}

inline std::string lowercase(View raw) {
    std::string result(raw);
    for (char& c : result) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return result;
}

inline bool private_key(View lower) {
    for (auto tag : {"password", "passwd", "token", "secret", "authorization",
                     "api-key", "api_key", "apikey", "access-key", "access_key", "credential"})
        if (lower.find(tag) != View::npos) return true;
    return false;
}

inline Option option(View arg, bool wget, bool curl, bool interpreter) {
    constexpr auto next = View::npos;
    constexpr Option flag{Kind::plain, 0};
    if (arg.size() < 2 || arg.front() != '-') return flag;
    if (arg[1] == '-') {
        const size_t eq = arg.find('=');
        const size_t value = eq == next ? next : eq + 1;
        const auto key = lowercase(arg.substr(0, eq));
        if ((wget && key == "--output-document") || (curl && key == "--output"))
            return {Kind::output, value};
        if (curl && key == "--url") return {Kind::target, value};
        if (private_key(key) || one_of(key, {
            "--header", "--proxy-header", "--user", "--proxy-user", "--http-user",
            "--ftp-user", "--cookie", "--cookie-jar", "--post-data", "--post-file",
            "--body-data", "--body-file", "--data", "--data-raw", "--data-binary",
            "--data-urlencode", "--data-ascii", "--json", "--form", "--form-string",
            "--pass", "--passphrase", "--oauth2-bearer", "--aws-sigv4", "--url-query",
            "--proxy", "--preproxy", "--cert", "--proxy-cert", "--key", "--variable",
            "--execute", "--eval", "--command"}))
            return {Kind::confidential, value};
        if (one_of(key, {"--tries", "--timeout", "--connect-timeout", "--max-time",
                         "--retry", "--retry-delay", "--wait", "--limit-rate", "--request",
                         "--user-agent", "--referer", "--resolve", "--interface", "--output-dir",
                         "--directory-prefix", "--output-file", "--bind-address", "--dns-timeout",
                         "--read-timeout", "--method", "--proxy-port", "--max-redirs"}))
            return {Kind::operand, value};
        return flag;
    }
    // A cluster ends at the first option that takes a value (-qOfile, -fsSLo file).
    for (size_t i = 1; i < arg.size(); ++i) {
        const char ch = arg[i];
        size_t value = i + 1;
        if (value == arg.size()) value = next;
        else if (arg[value] == '=') ++value;
        if ((wget && ch == 'O') || (curl && ch == 'o')) return {Kind::output, value};
        if (curl) {
            if (View("HuUdbFcEx").find(ch) != next) return {Kind::confidential, value};
            if (View("AmXeDwrTzKQYy").find(ch) != next) return {Kind::operand, value};
        } else if (wget) {
            if (ch == 'e') return {Kind::confidential, value};
            if (View("tToaiPUwQDXAIYBRl").find(ch) != next) return {Kind::operand, value};
        } else {
            if (i==1 && View("HuUdb").find(ch) != next) return {Kind::confidential, value};
            if ((ch == 'c' || ch == 'e' || ch == 'r') && (arg.size()==2 || interpreter))
                return {Kind::script, value};
        }
    }
    return flag;
}

// Both consumers use the same classification. In particular a header value
// is never interpreted as the first file or as a destination address.
template<class Visit>
inline void visit(const Args& args, Visit emit) {
    if (args.empty()) return;
    const auto program = command_ds::get_basename(args.front());
    const bool wget = program == "wget", curl = program == "curl";
    const bool interpreter = one_of(program, {"sh", "bash", "dash", "zsh", "ksh", "ash", "fish",
                                               "python", "python3", "perl", "ruby", "node", "php", "lua"});
    bool options = true;
    for (size_t i = 1; i < args.size(); ++i) {
        const View arg = args[i];
        if (options && arg == "--") {
            options = false;
            emit(Kind::plain, View{}, arg);
            continue;
        }
        auto opt = options ? option(arg, wget, curl, interpreter) : Option{Kind::plain, 0};
        if (opt.kind == Kind::plain) {
            const bool positional = !options || (!arg.empty() && arg.front() != '-');
            emit((wget || curl) && positional ? Kind::target : Kind::plain, View{}, arg);
        } else if (opt.value == View::npos) {
            emit(Kind::plain, View{}, arg);
            if (i+1 < args.size()) emit(opt.kind, View{}, args[++i]);
        } else {
            emit(opt.kind, arg.substr(0, opt.value), arg.substr(opt.value));
        }
        if (opt.kind == Kind::script) break;
    }
}

// Strip URL credentials, query and fragment before deriving any file name.
inline std::string url(View input) {
    input = input.substr(0, input.find_first_of("?#"));
    auto scheme = input.find("://");
    auto start = scheme == View::npos ? 0 : scheme+3;
    auto at = input.rfind('@', input.find('/', start));
    if (at == View::npos || at < start) return std::string(input);
    return std::string(input.substr(0, start)) + std::string(input.substr(at+1));
}

inline bool sensitive(View word) {
    auto lower = lowercase(word);
    return private_key(lower) || lower.find("cookie:") != View::npos ||
           lower.find("bearer ") != View::npos || lower.find("cookie=") != View::npos;
}

inline std::string render(const Args& args, bool& changed) {
    if (args.empty()) return {};
    std::string text = args.front().find("://")==std::string::npos ? args.front() : url(args.front());
    if (sensitive(text)) text = "[redacted]";
    changed = text != args.front();
    visit(args, [&](Kind kind, View prefix, View value) {
        text += ' ';
        text += prefix;
        if (kind == Kind::confidential || kind == Kind::script) {
            text += "[redacted]";
            changed = true;
            return;
        }
        const bool link = kind == Kind::target || value.find("://") != View::npos;
        const auto clean = link ? url(value) : std::string(value);
        if (clean != value) changed = true;
        if (sensitive(clean)) {
            changed = true;
            text += "[redacted]";
        } else text += clean;
    });
    return text;
}
} // namespace argument_detail

inline command_ds::Result analyze(const Args& args) {
    using namespace argument_detail;
    if (args.empty()) return {};
    const auto program = command_ds::get_basename(args.front());
    if (program != "wget" && program != "curl") return command_ds::analyze_args(args);
    command_ds::Result result{true, {}, {}};
    bool output = false;
    visit(args, [&](Kind kind, View, View value) {
        if (kind == Kind::output) {
            output = true;
            result.filenames.clear();
            if (!value.empty() && !sensitive(value) && value.find("://") == View::npos)
                result.filenames.emplace_back(value);
        }
        if (kind != Kind::target || value.empty()) return;
        const auto clean = url(value);
        const auto host = command_ds::extract_host_from_url(clean);
        if (!command_ds::is_valid_ip(host)) return;
        result.ips.push_back(host);
        if (output || result.ips.size() != 1) return;
        const auto slash = clean.rfind('/');
        if (slash == std::string::npos || slash+1 == clean.size()) return;
        if (clean.find("://") != std::string::npos && slash == clean.find("://")+2) return;
        auto name = clean.substr(slash+1);
        if (!sensitive(name)) result.filenames.push_back(std::move(name));
    });
    return result;
}

inline bool needs_redaction(const Args& args) {
    bool changed = false;
    argument_detail::render(args, changed);
    return changed;
}

inline std::string evidence(const Args& args) {
    bool changed = false;
    return display(argument_detail::render(args, changed), 1024);
}
} // namespace bdw_commands
