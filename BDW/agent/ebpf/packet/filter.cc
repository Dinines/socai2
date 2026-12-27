#include "bdw_packet_filter.h"

#include <cerrno>
#include <sys/socket.h>

#ifdef BDW_ENABLE_EBPF
extern "C" int bdw_packet_attach_ebpf(int fd);
#endif

namespace bdw::packet {

AttachResult attach_filter(int fd, const sock_fprog &classic) noexcept {
#ifdef BDW_ENABLE_EBPF
    const int error = bdw_packet_attach_ebpf(fd);
#else
    const int error = ENOTSUP;
#endif
    if (!error) return {Backend::ebpf, 0, 0};
    if (setsockopt(fd, SOL_SOCKET, SO_ATTACH_FILTER, &classic, sizeof(classic)) < 0)
        return {Backend::failed, error, errno};
    return {Backend::classic, error, 0};
}

} // namespace bdw::packet
