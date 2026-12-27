// SPDX-License-Identifier: BSD-2-Clause
#include <linux/bpf.h>
#include <linux/if_ether.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_endian.h>

// Keep the same byte accesses and snapshot length as tcp_or_udpbpfcode.
// skb_load_bytes handles non-linear buffers and fails on short reads.
#define LOAD(offset, value) bpf_skb_load_bytes(skb, offset, &(value), sizeof(value))
#define ACCEPT 0x40000

SEC("socket")
int bdw_filter(struct __sk_buff *skb)
{
    __be16 type, fragment;
    __u8 protocol, first, flags;

    if (LOAD(12, type))
        return 0;
    if (type == bpf_htons(ETH_P_IP)) {
        if (LOAD(23, protocol))
            return 0;
        if (protocol == 17)
            return ACCEPT;
        if (protocol != 6 || LOAD(20, fragment) || (bpf_ntohs(fragment) & 0x1fff))
            return 0;
        if (LOAD(14, first) || LOAD(27 + 4 * (first & 0xf), flags))
            return 0;
        return flags == 0x02 ? ACCEPT : 0;
    }
    if (type == bpf_htons(ETH_P_IPV6)) {
        if (LOAD(20, protocol))
            return 0;
        if (protocol == 44 && LOAD(54, protocol))
            return 0;
        return protocol == 17 ? ACCEPT : 0;
    }
    return 0;
}

char LICENSE[] SEC("license") = "Dual BSD/GPL";
