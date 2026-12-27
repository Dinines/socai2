#include "resolve.h"
#include <cstdlib>
#include <iostream>

using namespace bdw::owner;
using namespace bdw::owner::detail;
using namespace std::string_literals;
#define CHECK(expr) do { if (!(expr)) { std::cerr << "failed check on line " << __LINE__ << '\n'; std::exit(1); } } while (0)

namespace {
const owner_identity candidate{12000, 2, 80, 41};
struct Synthetic {
    owner_identity before = candidate, after = candidate;
    std::string raw = "/tool\0--opt\0"s;
    bool available = true, recheck = true, partial = false, shared = false;
    unsigned int scans = 0, reads = 0;

    bool scan(owner_query& q, unsigned int tgid) {
        ++scans;
        CHECK(tgid == (scans == 1 ? 0 : before.tgid));
        CHECK(tgid == q.check_tgid);
        if (!tgid) q.fd = 9;
        else CHECK(q.fd == 9);
        if (!(tgid ? recheck : available)) return false;
        auto hit = tgid ? after : before;
        if (hit.tgid) consider(&q, &hit, q.key.pid_ns);
        if (shared) {
            ++hit.tgid;
            consider(&q, &hit, q.key.pid_ns);
        }
        q.complete = !partial;
        return true;
    }
    size_t command(unsigned int tgid, Command& buffer) {
        CHECK(tgid == before.tgid);
        ++reads;
        const auto n = std::min(buffer.size(), raw.size());
        std::copy_n(raw.begin(), n, buffer.begin());
        return n;
    }
};

void exercise(const owner_key& key, Synthetic fake, Status expected, unsigned scans, unsigned reads) {
    uint64_t pid = 999;
    char text[256] = "previous";
    CHECK(resolve(key, fake, pid, text) == expected);
    CHECK(fake.scans == scans && fake.reads == reads);
    if (expected == Status::found) {
        CHECK(pid == candidate.tgid && std::string(text) == "/tool --opt ");
    } else {
        CHECK(pid == 0 && text[0] == 0);
    }
}
}

int main() {
    owner_key key{};
    key.pid_ns = 11;
    key.net_ns = 22;
    const std::string src = "192.0.2.10", dst = "198.51.100.2";
    CHECK(!fill_key(key, src, 65536, dst, 443, 6));
    CHECK(!fill_key(key, src, 1200, dst, 0, 6));
    CHECK(!fill_key(key, src, 1200, dst, 443, 1));
    CHECK(!fill_key(key, "::1", 1200, dst, 443, 6));
    CHECK(!fill_key(key, src + "\0x"s, 1200, dst, 443, 6));
    CHECK(fill_key(key, src, 1200, dst, 443, 6));
    CHECK(key.src == htonl(0xc000020a) && key.dst == htonl(0xc6336402));
    CHECK(same_endpoint(&key, &key));
    auto other = key;
    ++other.src; CHECK(!same_endpoint(&key, &other));
    other = key; ++other.dst; CHECK(!same_endpoint(&key, &other));
    other = key; ++other.src_port; CHECK(!same_endpoint(&key, &other));
    other = key; ++other.dst_port; CHECK(!same_endpoint(&key, &other));
    other = key; ++other.net_ns; CHECK(!same_endpoint(&key, &other));
    other = key; other.protocol = 17; CHECK(!same_endpoint(&key, &other));

    owner_query q{};
    q.key = key;
    consider(&q, &candidate, key.pid_ns);
    consider(&q, &candidate, key.pid_ns);
    CHECK(!q.invalid && same_holder(&q.hit, &candidate));
    auto second = candidate;
    ++second.inode;
    consider(&q, &second, key.pid_ns);
    CHECK(q.invalid);
    q.invalid = 0;
    consider(&q, &candidate, key.pid_ns + 1);
    CHECK(q.invalid);

    exercise(key, {}, Status::found, 2, 1);
    exercise(other, {}, Status::found, 2, 1);
    Synthetic s;
    s.available = false; exercise(key, s, Status::unavailable, 1, 0);
    s = {}; s.partial = true; exercise(key, s, Status::unknown, 1, 0);
    s = {}; s.before = {}; exercise(key, s, Status::unknown, 1, 0);
    s = {}; s.shared = true; exercise(key, s, Status::unknown, 1, 0);
    s = {}; s.raw.clear(); exercise(key, s, Status::unknown, 1, 1);
    s = {}; s.raw = std::string(256, 'x') + '\0'; exercise(key, s, Status::unknown, 1, 1);
    s = {}; s.raw = "two words\0"s; exercise(key, s, Status::unknown, 1, 1);
    s = {}; s.recheck = false; exercise(key, s, Status::unknown, 2, 1);
    s = {}; s.after = {}; exercise(key, s, Status::unknown, 2, 1);
    s = {}; ++s.after.tgid; exercise(key, s, Status::unknown, 2, 1);
    s = {}; ++s.after.start_ns; exercise(key, s, Status::unknown, 2, 1);
    s = {}; ++s.after.exec_id; exercise(key, s, Status::unknown, 2, 1);
    s = {}; ++s.after.inode; exercise(key, s, Status::unknown, 2, 1);

    // Invalid input returns before loading or reading any OS state.
    uint64_t pid = 1;
    char text[256] = "old";
    CHECK(lookup(src, 0, dst, 443, 6, pid, text) == Status::unknown);
    CHECK(!pid && !text[0]);
#ifndef BDW_OWNER_BPF
    CHECK(lookup(src, 1200, dst, 443, 6, pid, text) == Status::unavailable);
#endif
    stop();
    stop();
    return 0;
}
