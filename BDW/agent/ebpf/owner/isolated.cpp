// Explicit opt-in only, never registered with CTest. Run as PID 1 in
// a private PID and network namespace with the test binary as entrypoint.
#include "owner.h"
#include <arpa/inet.h>
#include <unistd.h>
#include <cstdio>
#include <cstring>
using namespace bdw::owner;
bool check(int type) {
    int peer = socket(AF_INET, type, 0), client = socket(AF_INET, type, 0);
    sockaddr_in remote{}, local{};
    remote.sin_family = AF_INET;
    remote.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    socklen_t size = sizeof(remote);
    if (peer < 0 || client < 0 || bind(peer, (sockaddr*)&remote, size) ||
        getsockname(peer, (sockaddr*)&remote, &size) ||
        (type == SOCK_STREAM && listen(peer, 1)) ||
        connect(client, (sockaddr*)&remote, size) ||
        getsockname(client, (sockaddr*)&local, &size)) return false;
    const auto protocol = type == SOCK_STREAM ? IPPROTO_TCP : IPPROTO_UDP;
    const auto name = type == SOCK_STREAM ? "tcp" : "udp";
    uint64_t pid = 0;
    char text[256]{};
    const std::string loop = "127.0.0.1";
    const auto sport = ntohs(local.sin_port), dport = ntohs(remote.sin_port);
    const auto status = lookup(loop, sport, loop, dport, protocol, pid, text);
    bool pass = status == Status::found && pid == 1 &&
                std::string_view(text).substr(0, 12) == "/check/test ";
    printf("isolated %s: %s\n", name, pass ? "found" :
        (status == Status::unavailable ? "unavailable" : "unknown"));
    close(client);
    close(peer);
    if (!pass) return false;
    const auto closed = lookup(loop, sport, loop, dport, protocol, pid, text);
    return closed == Status::unknown && !pid && !text[0];
}
int main(int argc, char** argv) {
    if (getpid() != 1 || argc != 2 || strcmp(argv[1], "--isolated-owner-test")) return 77;
    const bool tcp = check(SOCK_STREAM);
    const bool udp = check(SOCK_DGRAM);
    stop();
    return !(tcp && udp);
}
