#include "bdw_packet_filter.h"
#include "classic.h"
#include "decode.h"
#include "outbound.h"

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <dirent.h>
#include <sys/socket.h>
#include <unistd.h>
#include <vector>

namespace {
using namespace bdw::packet;
using Frame = std::array<unsigned char, 80>;

void check(bool ok, const char *what) {
    if (!ok) {
        std::fprintf(stderr, "failed: %s\n", what);
        std::exit(1);
    }
}

int fd_count() {
    auto *dir = opendir("/proc/self/fd");
    check(dir, "fd inventory");
    int count = 0;
    while (readdir(dir)) ++count;
    closedir(dir);
    return count;
}

struct Pair {
    int fd[2];
    Pair() { check(socketpair(AF_UNIX, SOCK_DGRAM, 0, fd) == 0, "socketpair"); }
    ~Pair() { close(fd[0]); close(fd[1]); }

    bool accepted(const Frame &frame, std::size_t n) const {
        check(send(fd[0], frame.data(), n, 0) == static_cast<ssize_t>(n), "send");
        Frame bytes{};
        const auto r = recv(fd[1], bytes.data(), bytes.size(), MSG_DONTWAIT);
        if (r < 0 && errno == EAGAIN) return false;
        check(r == static_cast<ssize_t>(n) &&
              std::equal(frame.begin(), frame.begin() + n, bytes.begin()), "unaltered frame");
        return true;
    }
};

Frame ipv4(unsigned char protocol, unsigned char ihl = 5) {
    Frame f{};
    f[12] = 8;
    f[14] = 0x40 | ihl;
    f[17] = 4 * ihl + (protocol == IPPROTO_TCP ? 20 : 8);
    f[23] = protocol;
    f[26] = 192; f[28] = 2; f[29] = 1;
    f[30] = 192; f[32] = 2; f[33] = 2;
    auto t = ETH_HLEN + 4 * ihl;
    f[t] = 1; f[t + 1] = 2;
    f[t + 2] = 3; f[t + 3] = 4;
    if (protocol == IPPROTO_TCP) {
        f[t + 12] = 0x50;
        f[t + 13] = 2;
    } else {
        f[t + 5] = 8;
    }
    return f;
}

void exercise_outbound() {
    using Clock = std::chrono::steady_clock;
    using namespace std::chrono_literals;
    const auto start = Clock::time_point{} + 1s;
    const std::vector<std::string> local{"192.0.2.1", "192.0.2.11"};
    const std::vector<std::string> both{"192.0.2.1", "192.0.2.2"};
    OutboundFlows flows(10);
    auto decode = [](Frame f, bool reverse) {
        // The generated frames have a 20-byte IPv4 header. Reverse both
        // endpoints before decoding to exercise the inbound path as well.
        if (reverse) {
            std::swap_ranges(f.begin() + 26, f.begin() + 30, f.begin() + 30);
            std::swap_ranges(f.begin() + 34, f.begin() + 36, f.begin() + 36);
        }
        Tuple t{};
        check(decode_frame(f.data(), ETH_HLEN + f[17], t), "decode directional frame");
        return t;
    };
    const auto syn = ipv4(IPPROTO_TCP);
    const auto udp = ipv4(IPPROTO_UDP);
    for (const auto &frame : {syn, udp}) {
        auto out = decode(frame, false);
        auto in = decode(frame, true);
        check(!flows.accept(out, local, false, start), "local source without outgoing flag");
        check(!flows.accept(in, local, true, start), "outgoing flag without local source");
        check(!flows.accept(out, {"192.0.2.3"}, true, start), "neither endpoint local");
        check(!flows.accept(out, both, true, start), "both endpoints local");
        check(!flows.accept(in, both, false, start), "local peer cannot seed inbound state");
    }
    const auto tcp = decode(syn, false);
    check(tcp.syn_sequence == 0u, "zero is a valid initial sequence");
    check(!flows.accept(decode(syn, true), local, false, start), "inbound SYN");
    Frame ack = syn;
    ack[47] = 0x12;
    Tuple response{};
    check(!decode_frame(ack.data(), 54, response) || !flows.accept(response, local, true, start),
          "outbound SYN ACK is not an initiation");
    check(flows.accept(tcp, local, true, start), "first outbound SYN");
    check(!flows.accept(tcp, local, true, start + 1s), "same sequence retransmission");
    Frame next = syn;
    next[38] = 0x80;
    next[41] = 0x01;
    const auto restarted = decode(next, false);
    check(restarted.syn_sequence == 0x80000001u &&
          flows.accept(restarted, local, true, start + 2s), "new sequence on same TCP endpoints");
    check(!flows.accept(restarted, local, true, start + 3s), "new SYN retransmission");

    // Same addresses and ports as the live TCP flow, independent protocol.
    const auto request = decode(udp, false);
    const auto reply = decode(udp, true);
    check(flows.accept(request, local, true, start + 3s), "outbound UDP first packet");
    check(!flows.accept(request, local, true, start + 4s), "outbound UDP repeat");
    check(!flows.accept(reply, local, false, start + 11s), "UDP reply refreshes but is not emitted");
    check(!flows.accept(request, local, true, start + 15s), "reply kept outbound UDP active");
    check(flows.accept(request, local, true, start + 25s), "UDP idle boundary");
    check(flows.accept(restarted, local, true, start + 25s), "TCP sequence after idle");

    OutboundFlows passive(10);
    check(!passive.accept(reply, local, false, start), "peer initiated UDP");
    check(!passive.accept(request, local, true, start + 7s), "local UDP response");
    check(!passive.accept(request, local, true, start + 12s), "response kept passive UDP active");
    for (auto byte : {29, 33, 35, 37}) {
        Frame other = udp;
        other[byte] += 10;
        auto distinct = decode(other, false);
        check(passive.accept(distinct, local, true, start + 12s), "independent UDP endpoint");
    }
    check(passive.accept(request, local, true, start + 23s), "local initiation after passive expiry");
    check(!passive.accept(request, local, true, start + 24s), "restarted UDP repeat");

    OutboundFlows bounded(10, 1);
    check(bounded.accept(request, local, true, start) &&
          bounded.accept(tcp, local, true, start + 1s) &&
          bounded.accept(request, local, true, start + 2s), "evicted endpoint is new again");
}

bool exercise(bool require_ebpf) {
    Pair reference, candidate;
    const auto classic = classic_filter();
    check(setsockopt(reference.fd[1], SOL_SOCKET, SO_ATTACH_FILTER, &classic, sizeof(classic)) == 0,
          "reference cBPF");
    const int before = fd_count();
    const auto result = attach_filter(candidate.fd[1], classic);
    check(result.backend != Backend::failed && result.classic_error == 0 &&
          ((result.backend == Backend::ebpf && result.ebpf_error == 0) ||
           (result.backend == Backend::classic && result.ebpf_error > 0)), "attach state");
    check(fd_count() == before, "loader released descriptors");
    std::printf("backend=%s ebpf_errno=%d\n",
                result.backend == Backend::ebpf ? "ebpf" : "classic", result.ebpf_error);
    if (require_ebpf && result.backend != Backend::ebpf) {
        check(result.ebpf_error == EPERM || result.ebpf_error == EACCES ||
              result.ebpf_error == ENOSYS || result.ebpf_error == EOPNOTSUPP, "eBPF load");
        return false;
    }

    auto compare = [&](const char *label, const Frame &f, std::size_t n, bool accepted, bool tuple) {
        check(reference.accepted(f, n) == accepted, label);
        check(candidate.accepted(f, n) == accepted, label);
        Tuple t;
        check((accepted && decode_ipv4(f.data(), n, {"192.0.2.1"}, t)) == tuple, label);
        if (tuple) {
            check(t.src_ip == "192.0.2.1" && t.dst_ip == "192.0.2.2" && t.protocol == f[23] &&
                  t.src_port == 258 && t.dst_port == 772, "tuple fields");
            check(!decode_ipv4(f.data(), n, {"192.0.2.2"}, t), "non-local source");
        }
    };

    auto f = ipv4(IPPROTO_TCP);
    compare("syn", f, 54, true, true);
    compare("repeat", f, 54, true, true);
    compare("short flags", f, 47, false, false);
    compare("short tcp", f, 48, true, false);
    f[47] = 0x12; compare("syn ack", f, 54, false, false);
    f[47] = 0xc2; compare("ecn", f, 54, false, false);
    f[47] = 2; f[21] = 1; compare("tcp fragment", f, 54, false, false);
    f[21] = 0; f[20] = 0x20; compare("tcp first", f, 54, true, true);
    f[46] = 0xf0; compare("bad tcp offset", f, 54, true, false);
    compare("ip options", ipv4(IPPROTO_TCP, 6), 58, true, true);
    compare("other protocol", ipv4(IPPROTO_ICMP), 42, false, false);

    f = ipv4(IPPROTO_UDP);
    compare("udp", f, 42, true, true);
    compare("short ethernet", f, 13, false, false);
    compare("short ip protocol", f, 23, false, false);
    compare("short ip", f, 24, true, false);
    compare("short udp", f, 41, true, false);
    f[39] = 16; compare("udp length", f, 42, true, false);
    f[20] = 0x20; compare("udp first", f, 42, true, true);
    f[21] = 1; compare("udp later", f, 42, true, false);
    f = ipv4(IPPROTO_UDP);
    f[17] = 21; compare("short total length", f, 42, true, false);
    f[17] = 28; f[14] = 0x44; compare("invalid ihl", f, 42, true, false);
    f[14] = 0x65; compare("invalid ip version", f, 42, true, false);
    f[14] = 0x45; f[12] = 0x81; compare("vlan", f, 42, false, false);
    f[12] = 0x86; f[13] = 0xdd;
    f[20] = 17; compare("ipv6 udp", f, 62, true, false);
    f[20] = 6; compare("ipv6 tcp", f, 74, false, false);
    f[20] = 44; f[54] = 17;
    compare("ipv6 fragment", f, 70, true, false);
    compare("ipv6 short fragment", f, 54, false, false);
    f[54] = 6; compare("ipv6 fragment tcp", f, 70, false, false);

    const auto failed = attach_filter(-1, classic);
    check(failed.backend == Backend::failed && failed.ebpf_error > 0 &&
          failed.classic_error == EBADF, "both paths failed");
    return true;
}
} // namespace

int main(int argc, char **argv) {
    const auto before = fd_count();
    exercise_outbound();
    const bool ran = exercise(argc > 1 && std::string(argv[1]) == "--require-ebpf");
    check(fd_count() == before, "sockets closed");
    return ran ? 0 : 77;
}
