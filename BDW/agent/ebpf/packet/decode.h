#pragma once

#include <algorithm>
#include <arpa/inet.h>
#include <cstddef>
#include <cstdint>
#include <linux/if_ether.h>
#include <string>
#include <optional>
#include <utility>
#include <vector>

namespace bdw::packet {

struct Tuple {
    std::string src_ip, dst_ip;
    std::uint16_t src_port, dst_port;
    std::uint8_t protocol;
    std::optional<std::uint32_t> syn_sequence;
};

inline std::uint16_t read_be16(const unsigned char *p) {
    return (p[0] << 8) | p[1];
}

// Ethernet does not align the IP and transport headers. Read bytes, not
// struct pointers. recvfrom's length and the IPv4 length both bound reads.
inline bool decode_frame(const unsigned char *frame, std::size_t size, Tuple &out) {
    if (size < ETH_HLEN + 20 || read_be16(frame + 12) != ETH_P_IP) return false;
    const auto *ip = frame + ETH_HLEN;
    const unsigned ihl = 4 * (ip[0] & 0xf);
    const unsigned total = read_be16(ip + 2);
    const unsigned fragment = read_be16(ip + 6);
    if ((ip[0] >> 4) != 4 || ihl < 20 || total < ihl || total > size - ETH_HLEN ||
        (fragment & 0x1fff)) return false;

    const unsigned payload = total - ihl;
    const auto *transport = ip + ihl;
    if (ip[9] == IPPROTO_TCP) {
        if (payload < 20) return false;
        const unsigned header = 4 * (transport[12] >> 4);
        if (header < 20 || header > payload) return false;
    } else if (ip[9] == IPPROTO_UDP) {
        if (payload < 8) return false;
        const unsigned length = read_be16(transport + 4);
        // The first fragment carries the UDP length for the complete datagram.
        if (length < 8 || (!(fragment & 0x2000) && length > payload)) return false;
    } else {
        return false;
    }

    char src[INET_ADDRSTRLEN], dst[INET_ADDRSTRLEN];
    if (!inet_ntop(AF_INET, ip + 12, src, sizeof(src)) ||
        !inet_ntop(AF_INET, ip + 16, dst, sizeof(dst)))
        return false;
    out = {src, dst, read_be16(transport), read_be16(transport + 2), ip[9], std::nullopt};
    if (out.protocol == IPPROTO_TCP && transport[13] == 0x02)
        out.syn_sequence = (std::uint32_t(read_be16(transport + 4)) << 16) |
                            read_be16(transport + 6);
    return true;
}

inline bool decode_ipv4(const unsigned char *frame, std::size_t size,
                        const std::vector<std::string> &local_addresses, Tuple &out) {
    Tuple decoded;
    if (!decode_frame(frame, size, decoded) ||
        std::find(local_addresses.begin(), local_addresses.end(), decoded.src_ip) == local_addresses.end())
        return false;
    out = std::move(decoded);
    return true;
}

} // namespace bdw::packet
