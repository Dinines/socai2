#pragma once

#include <linux/filter.h>

namespace bdw::packet {

enum class Backend { ebpf, classic, failed };

struct AttachResult {
    Backend backend;
    int ebpf_error;     // Positive errno on failure, ENOTSUP for a classic-only build.
    int classic_error;  // Zero on success or if no fallback was needed.
};

// The caller owns fd and must close it on failure, before enabling reception.
AttachResult attach_filter(int fd, const sock_fprog &classic) noexcept;

} // namespace bdw::packet
