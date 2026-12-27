#pragma once

#include <algorithm>
#include <charconv>
#include <sstream>
#include <string>
#include <string_view>

namespace net_hs_scanner {

// netstat can omit the state column on UDP sockets. Verify the tuple even
// after the command's text filter, which can also return longer port numbers.
inline int owner_pid(const std::string &rows, const std::string &address,
                     int source_port, int destination_port, int protocol,
                     std::string_view source = {}) {
    if (protocol != 6 && protocol != 17) return -1;
    const auto remote = address + ":" + std::to_string(destination_port);
    const auto port = std::to_string(source_port);
    std::istringstream input(rows);
    std::string row;
    int candidate = -1;
    while (std::getline(input, row)) {
        std::istringstream fields(row);
        std::string transport, rx, tx, local, peer, owner;
        if (!(fields >> transport >> rx >> tx >> local >> peer)) continue;
        const auto colon = local.rfind(':');
        if (transport != (protocol == 6 ? "tcp" : "udp") || peer != remote ||
            colon == std::string::npos || local.substr(colon + 1) != port) continue;
        if (!source.empty() && local.substr(0, colon) != source) continue;
        // A second matching socket, even one with a hidden PID, is ambiguous.
        // A single netstat row cannot prove exclusive FD ownership.
        if (candidate > 0 || !(fields >> owner)) return -1;
        if (owner.find('/') == std::string::npos && !(fields >> owner)) return -1;
        const auto slash = owner.find('/');
        if (slash == std::string::npos || slash + 1 == owner.size()) return -1;
        int pid = -1;
        const auto parsed = std::from_chars(owner.data(), owner.data() + slash, pid);
        if (parsed.ec != std::errc{} || parsed.ptr != owner.data() + slash || pid <= 0) return -1;
        candidate = pid;
    }
    return candidate;
}

// Keep the historical 255-byte display limit, but never compare a truncated
// argv[0] or turn whitespace inside it into a trustworthy program boundary.
inline bool owner_text(std::string_view raw, char (&output)[256]) {
    const auto end = raw.find('\0');
    if (end == 0 || end >= sizeof(output) ||
        raw.substr(0, end).find_first_of(" \r\n\t\v\f") != std::string_view::npos) return false;
    const auto size = std::min(raw.size(), sizeof(output) - 1);
    std::replace_copy(raw.begin(), raw.begin() + size, output, '\0', ' ');
    output[size] = '\0';
    return true;
}
} // namespace net_hs_scanner
