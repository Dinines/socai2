#pragma once
#include "owner.h"
#include "query.h"
#include "network_owner.h"
#include <arpa/inet.h>
#include <array>

namespace bdw::owner::detail {
inline bool fill_key(owner_key& key, const std::string& src, uint32_t sport,
                     const std::string& dst, uint32_t dport, uint16_t protocol) {
    if ((protocol != IPPROTO_TCP && protocol != IPPROTO_UDP) ||
        !sport || sport > UINT16_MAX || !dport || dport > UINT16_MAX ||
        src.find('\0') != std::string::npos || dst.find('\0') != std::string::npos ||
        inet_pton(AF_INET, src.c_str(), &key.src) != 1 || !key.src ||
        inet_pton(AF_INET, dst.c_str(), &key.dst) != 1 || !key.dst)
        return false;
    key.src_port = sport;
    key.dst_port = dport;
    key.protocol = protocol;
    return true;
}

using Command = std::array<char, 256>;
template<class Reader>
Status resolve(const owner_key& key, Reader& reader, uint64_t& pid, char (&text)[256]) {
    pid = 0;
    text[0] = '\0';
    owner_query first{};
    first.key = key;
    if (!reader.scan(first, 0)) return Status::unavailable;
    if (first.invalid || !first.complete || !first.hit.tgid) return Status::unknown;

    Command raw{};
    auto size = reader.command(first.hit.tgid, raw);
    char display[256]{};
    if (!size || size > raw.size() ||
        !net_hs_scanner::owner_text(std::string_view(raw.data(), size), display))
        return Status::unknown;

    // Recheck only the selected holder and descriptor. A lost candidate or a failed
    // recheck must not be replaced by the first row of a less precise backend.
    owner_query last{};
    last.key = key;
    last.fd = first.fd;
    last.check_tgid = first.hit.tgid;
    if (!reader.scan(last, first.hit.tgid) || !last.complete || last.invalid ||
        !same_holder(&first.hit, &last.hit))
        return Status::unknown;
    pid = first.hit.tgid;
    std::copy_n(display, sizeof(display), text);
    return Status::found;
}
} // namespace bdw::owner::detail
