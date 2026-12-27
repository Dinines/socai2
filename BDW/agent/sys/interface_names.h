#pragma once

#include <net/if.h>
#include <string>
#include <unordered_set>

namespace bdw_config {
inline bool specified_interface(const std::string &name) {
    return !name.empty() && name != "eth_placeholder" && name.size() < IFNAMSIZ &&
           name.find_first_of(" \t\r\n\v\f/") == std::string::npos &&
           name.find('\0') == std::string::npos;
}

inline void remove_unspecified_interfaces(std::unordered_set<std::string> &names) {
    for (auto it = names.begin(); it != names.end();) {
        if (specified_interface(*it)) ++it;
        else it = names.erase(it);
    }
}
} // namespace bdw_config
