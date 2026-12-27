#include "bdw_packet_filter.h"
#include "classic.h"

#include <cstdio>
#include <sys/socket.h>
#include <unistd.h>

extern "C" int bdw_owner_start(void);
extern "C" void bdw_owner_reset(void);

int main(int argc, char **) {
    if (argc != 1) return 1;

    // Protocol zero and no bind keep this temporary socket from receiving packets.
    const int fd = socket(AF_PACKET, SOCK_RAW | SOCK_CLOEXEC, 0);
    if (fd < 0) return 2;
    const auto filter = bdw::packet::attach_filter(fd, bdw::packet::classic_filter());
    const int closed = close(fd);
    if (filter.backend == bdw::packet::Backend::failed) return 3;
    if (closed != 0) return 1;

    // Attach the optional iterator only. Do not create or read an iterator FD.
    const bool owner = bdw_owner_start() != 0;
    bdw_owner_reset();

    const char *backend = filter.backend == bdw::packet::Backend::ebpf ? "ebpf" : "classic";
    if (std::printf("%s%s\n", backend, owner ? "+owner" : "") < 0) return 1;
    return std::fflush(stdout) == 0 ? 0 : 1;
}
