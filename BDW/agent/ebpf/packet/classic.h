#pragma once

#include <linux/filter.h>

namespace bdw::packet {

inline struct sock_filter tcp_or_udpbpfcode[] = {
        BPF_STMT(BPF_LD + BPF_H + BPF_ABS, 12),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x800, 0, 8),
        BPF_STMT(BPF_LD + BPF_B + BPF_ABS, 23),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x6, 0, 5),
        BPF_STMT(BPF_LD + BPF_H + BPF_ABS, 20),
        BPF_JUMP(BPF_JMP + BPF_JSET + BPF_K, 0x1fff, 11, 0),
        BPF_STMT(BPF_LDX + BPF_B + BPF_MSH, 14),
        BPF_STMT(BPF_LD + BPF_B + BPF_IND, 27),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x2, 7, 8),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x11, 6, 7),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x86dd, 0, 6),
        BPF_STMT(BPF_LD + BPF_B + BPF_ABS, 20),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x11, 3, 0),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x2c, 0, 3),
        BPF_STMT(BPF_LD + BPF_B + BPF_ABS, 54),
        BPF_JUMP(BPF_JMP + BPF_JEQ + BPF_K, 0x11, 0, 1),
        BPF_STMT(BPF_RET + BPF_K, 0x40000),
        BPF_STMT(BPF_RET + BPF_K, 0),
};

inline sock_fprog classic_filter() noexcept {
    return {sizeof(tcp_or_udpbpfcode) / sizeof(sock_filter), tcp_or_udpbpfcode};
}

} // namespace bdw::packet
