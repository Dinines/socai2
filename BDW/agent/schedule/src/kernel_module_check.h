#pragma once

#include "investigation_deadline.h"
#include <regex>
#include <set>
#include <sstream>
#include <vector>

namespace bdw_inv::kernel_module {

// Reuse the investigation supervisor and the original absolute deadline. These
// fixed commands take literal arguments, not the ordinary command template's %s.
struct Output {
    std::string text;
    bool complete = false;
};

inline Output collect(const std::string& command, Deadline deadline,
                      std::size_t limit = std::string::npos) {
    detail::Collection collection(command.c_str(), deadline);
    Output result;
    result.text = collection.read(deadline, &result.complete, limit);
    return result;
}

inline std::string directoryCommand(const std::string& path) {
    std::string result = "ls -lh";
    if (path.empty()) return result;
    result += " -- '";
    for (char c : path) {
        if (c == '\'') result += "'\\''";
        else result += c;
    }
    return result + "'";
}

inline bool validKey(const std::string& key) {
    static const std::regex pattern(R"((?:[0-9A-Fa-f]{2})+|[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2})+)");
    return key.size() <= 256 && std::regex_match(key, pattern);
}

inline std::vector<std::string> moduleNames(const std::string& listing) {
    std::istringstream rows(listing);
    std::string line, name, size, used, by;
    if (!std::getline(rows, line)) return {};
    std::istringstream header(line);
    if (!(header >> name >> size >> used >> by) || name != "Module" ||
        size != "Size" || used != "Used" || by != "by" || (header >> line)) return {};

    static const std::regex validName("[A-Za-z0-9_][A-Za-z0-9_.-]*");
    std::set<std::string> seen;
    std::vector<std::string> modules;
    while (std::getline(rows, line)) {
        std::istringstream row(line);
        if (!(row >> name >> size >> used) || name.size() > 64 ||
            !std::regex_match(name, validName) || name.find("----") != std::string::npos ||
            size.find_first_not_of("0123456789") != std::string::npos ||
            used.find_first_not_of("0123456789") != std::string::npos ||
            !seen.insert(name).second) return {};
        modules.push_back(name);
    }
    // A final dash would overlap the wire separator before the key list.
    if (!modules.empty() && modules.back().back() == '-') return {};
    return modules;
}

inline std::string report(const std::string& path, const std::string& reference, Deadline deadline) {
    const auto listing = collect("lsmod", deadline);
    const auto directory = path.find('\0') == std::string::npos
        ? collect(directoryCommand(path), deadline) : Output{};
    auto raw = listing.text + " \n-----file desc-----\n" + directory.text;
    if (!listing.complete || !directory.complete || reference.size() <= 30 || !validKey(reference))
        return raw;
    const auto modules = moduleNames(listing.text);
    if (modules.empty()) return raw;

    std::string names, keys;
    for (const auto& name : modules) {
        auto key = collect("modinfo -F sig_key " + name, deadline, 258);
        if (!key.complete) return raw;
        if (!key.text.empty() && key.text.back() == '\n') {
            key.text.pop_back();
            if (!key.text.empty() && key.text.back() == '\r') key.text.pop_back();
        }
        if (!validKey(key.text)) return raw;
        if (!names.empty()) {
            names += '\n';
            keys += '\n';
        }
        names += name;
        keys += key.text;
    }
    raw.insert(0, reference + "----" + names + "----" + keys + "####\n");
    return raw;
}
} // namespace bdw_inv::kernel_module
