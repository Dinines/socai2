#include <errno.h>
#include <sys/socket.h>

// Some Linux UAPI releases predate libbpf's link-type declarations.
enum bpf_link_type;
#include "filter.skel.h"

int bdw_packet_attach_ebpf(int fd) {
    struct bdw_packet *object = bdw_packet__open();
    if (!object) return errno ? errno : EIO;
    int result = bdw_packet__load(object);
    if (!result) {
        const int program_fd = bpf_program__fd(object->progs.bdw_filter);
        if (setsockopt(fd, SOL_SOCKET, SO_ATTACH_BPF, &program_fd, sizeof(program_fd)) < 0)
            result = -errno;
    }
    // Successful SO_ATTACH_BPF keeps its own reference until the socket closes.
    bdw_packet__destroy(object);
    return -result;
}
