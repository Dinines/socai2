#include "resolve.h"
#ifdef BDW_OWNER_BPF
extern "C" {
int bdw_owner_start();
int bdw_owner_scan(owner_query*, unsigned int);
void bdw_owner_reset();
}
#include <fcntl.h>
#include <mutex>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace bdw::owner {
#ifdef BDW_OWNER_BPF
namespace {
bool ns_id(const char* path, unsigned int& id);
struct Reader {
    ~Reader() { bdw_owner_reset(); }
    bool scan(owner_query& q, unsigned int tgid) const {
        return bdw_owner_scan(&q, tgid);
    }

    size_t command(unsigned int pid, detail::Command& raw) const {
        const auto base = "/proc/" + std::to_string(pid);
        unsigned int ns, self;
        if (!ns_id((base + "/ns/pid").c_str(), ns) || !ns_id("/proc/thread-self/ns/pid", self) ||
            ns != self || !ns_id((base + "/ns/net").c_str(), ns) ||
            !ns_id("/proc/thread-self/ns/net", self) || ns != self) return 0;
        const auto path = base + "/cmdline";
        int fd = ::open(path.c_str(), O_RDONLY | O_CLOEXEC);
        if (fd < 0) return 0;
        auto n = ::read(fd, raw.data(), raw.size());
        ::close(fd);
        return n > 0 ? static_cast<size_t>(n) : 0;
    }
};

Reader reader;
std::mutex gate;
bool ns_id(const char* path, unsigned int& id) {
    struct stat info{};
    if (::stat(path, &info) || !info.st_ino || info.st_ino > UINT32_MAX) return false;
    id = info.st_ino;
    return true;
}
} // namespace
#endif

static Status lookup_impl(const std::string& src_ip, uint32_t src_port, const std::string& dst_ip,
              uint32_t dst_port, uint16_t protocol, uint64_t& pid, char (&text)[256],
              bool check_syn, uint32_t sequence) {
    pid = 0;
    text[0] = '\0';
    owner_key key{};
    if (!detail::fill_key(key, src_ip, src_port, dst_ip, dst_port, protocol))
        return Status::unknown;
    key.check_syn = check_syn;
    key.syn_sequence = sequence;
#ifdef BDW_OWNER_BPF
    std::lock_guard<std::mutex> lock(gate);
    if (!bdw_owner_start()) return Status::unavailable;
    if (!ns_id("/proc/thread-self/ns/net", key.net_ns) ||
        !ns_id("/proc/thread-self/ns/pid", key.pid_ns))
        return Status::unknown;
    return detail::resolve(key, reader, pid, text);
#else
    return Status::unavailable;
#endif
}

Status lookup(const std::string& src_ip, uint32_t src_port, const std::string& dst_ip,
              uint32_t dst_port, uint16_t protocol, uint64_t& pid, char (&text)[256]) {
    return lookup_impl(src_ip, src_port, dst_ip, dst_port, protocol, pid, text, false, 0);
}

Status lookup_syn(const std::string& src_ip, uint32_t src_port, const std::string& dst_ip,
                  uint32_t dst_port, uint32_t sequence, uint64_t& pid, char (&text)[256]) {
    return lookup_impl(src_ip, src_port, dst_ip, dst_port, IPPROTO_TCP, pid, text, true, sequence);
}

void stop() {
#ifdef BDW_OWNER_BPF
    std::lock_guard<std::mutex> lock(gate);
    bdw_owner_reset();
#endif
}
} // namespace bdw::owner
