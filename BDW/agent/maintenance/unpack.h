#pragma once

#include "stage_package.h"

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <utility>

namespace bdw_update {
namespace unpack_detail {
using detail::require;

struct Descriptor {
    int fd;
    explicit Descriptor(int value) : fd(value) { require(fd >= 0); }
    Descriptor(const Descriptor&) = delete;
    Descriptor& operator=(const Descriptor&) = delete;
    ~Descriptor() { if (fd >= 0) close(fd); }
};

// Walk from an open directory. No intermediate symlink may redirect a read,
// a temporary file, or the no-replace rename.
struct Path {
    static constexpr int flags = O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW;
    Descriptor parent;
    std::string name;

    explicit Path(const std::string& path) : parent(open(!path.empty() && path.front() == '/' ? "/" : ".", flags)) {
        require(!path.empty() && path.find('\0') == std::string::npos);
        size_t begin = path.front() == '/' ? 1 : 0;
        for (;;) {
            const auto end = path.find('/', begin);
            name = path.substr(begin, end - begin);
            require(!name.empty() && name != "." && name != "..");
            if (end == std::string::npos) break;
            Descriptor next(openat(parent.fd, name.c_str(), flags));
            std::swap(parent.fd, next.fd);
            begin = end + 1;
        }
    }

    int openRegular() const {
        struct stat st{};
        require(fstatat(parent.fd, name.c_str(), &st, AT_SYMLINK_NOFOLLOW) == 0 &&
                S_ISREG(st.st_mode));
        return openat(parent.fd, name.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    }
};

class Hash {
    detail::Digest ctx_{EVP_MD_CTX_new(), EVP_MD_CTX_free};
public:
    Hash() { require(ctx_ && EVP_DigestInit_ex(ctx_.get(), EVP_sha256(), nullptr) == 1); }
    void add(const void* data, size_t size) {
        require(EVP_DigestUpdate(ctx_.get(), data, size) == 1);
    }
    std::string finish() {
        unsigned char digest[EVP_MAX_MD_SIZE];
        unsigned int count = 0;
        require(EVP_DigestFinal_ex(ctx_.get(), digest, &count) == 1 && count == 32);
        return detail::encodeHex(digest, count);
    }
};

// Hash exactly the stream being extracted. Never reopen the input by name.
class Input {
    Descriptor file_;
    Hash hash_;
    uint64_t remaining_;
    ssize_t receive(char* data, size_t size) const {
        ssize_t n;
        do { n = read(file_.fd, data, size); } while (n < 0 && errno == EINTR);
        return n;
    }
public:
    explicit Input(const std::string& path) : file_(Path(path).openRegular()) {
        struct stat st{};
        require(fstat(file_.fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size >= 0);
        remaining_ = st.st_size;
    }
    uint64_t left() const { return remaining_; }
    void take(char* data, size_t size) {
        require(size <= remaining_);
        while (size) {
            const auto n = receive(data, size);
            require(n > 0);
            hash_.add(data, n);
            data += n;
            size -= n;
            remaining_ -= n;
        }
    }
    std::string finish() {
        char extra;
        require(!remaining_ && receive(&extra, 1) == 0);
        return hash_.finish();
    }
};

inline bool zero(const char* data, size_t size) {
    return std::all_of(data, data + size, [](char c) { return c == 0; });
}

inline uint64_t octal(const char* digits, size_t length) {
    uint64_t value = 0;
    for (size_t i = 0; i < length; ++i) {
        require(digits[i] >= '0' && digits[i] <= '7');
        value = value * 8 + digits[i] - '0';
    }
    return value;
}

inline void extract(Input& input, int directory, const Json& hashes, std::set<std::string>& seen) {
    // Only the publisher's USTAR subset. No prefix, link target, extended
    // headers, special nodes, or filesystem metadata taken from the archive.
    char header[512];
    input.take(header, sizeof(header));
    require(std::memcmp(header + 257, "ustar\0" "00", 8) == 0 && header[156] == '0' &&
            zero(header + 157, 100) && zero(header + 345, 167) &&
            header[135] == 0 && header[154] == 0 && header[155] == ' ');
    const auto checksum = octal(header + 148, 6);
    std::memset(header + 148, ' ', 8);
    uint64_t sum = 0;
    for (unsigned char c : header) sum += c;
    require(sum == checksum);
    const std::string name(header, strnlen(header, 100));
    require(hashes.contains(name) && std::find(releaseNames.begin(), releaseNames.end(), name) != releaseNames.end() &&
            zero(header + name.size(), 100 - name.size()) && seen.insert(name).second);
    auto length = octal(header + 124, 11);
    require(length > 0 && length <= input.left());
    const auto padding = (512 - length % 512) % 512;
    Descriptor output(openat(directory, name.c_str(),
                             O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW | O_WRONLY, 0600));
    char buffer[65536];
    Hash hash;
    while (length) {
        const size_t size = std::min<uint64_t>(sizeof(buffer), length);
        input.take(buffer, size);
        hash.add(buffer, size);
        for (size_t offset = 0; offset < size;) {
            const auto n = write(output.fd, buffer + offset, size - offset);
            if (n < 0 && errno == EINTR) continue;
            require(n > 0);
            offset += n;
        }
        length -= size;
    }
    input.take(buffer, padding);
    require(zero(buffer, padding) && hash.finish() == hashes.at(name));
    require(fchmod(output.fd, 0500) == 0 && fsync(output.fd) == 0);
    require(close(std::exchange(output.fd, -1)) == 0);
}
} // namespace unpack_detail

inline std::string fileSha256(const std::string& path) {
    unpack_detail::Input input(path);
    char buffer[65536];
    while (input.left()) input.take(buffer, std::min<uint64_t>(sizeof(buffer), input.left()));
    return input.finish();
}

inline void unpackRelease(const std::string& archive, const std::string& destination,
                          const VerifiedPackage& package) {
    using namespace unpack_detail;
    require(!destination.empty() && destination.front() == '/');
    const Path target(destination);
    const int parent = target.parent.fd;
    struct stat st{};
    require(fstat(parent, &st) == 0 && st.st_uid == geteuid() && (st.st_mode & 077) == 0);
    require(fstatat(parent, target.name.c_str(), &st, AT_SYMLINK_NOFOLLOW) == -1 && errno == ENOENT);
    const auto& manifest = package.manifest;
    const auto& hashes = manifest.at("components");
    require(verifyReleaseSet(manifest) && detail::unixSeconds() < package.until &&
            package.until <= detail::unsignedNumber(manifest.at("expires_at")));
    Input input(archive);
    require(input.left() == detail::unsignedNumber(manifest.at("size")) && input.left() % 512 == 0);
    unsigned char nonce[16];
    require(RAND_bytes(nonce, sizeof(nonce)) == 1);
    const auto temporary = ".unpack-" + detail::encodeHex(nonce, sizeof(nonce));
    require(mkdirat(parent, temporary.c_str(), 0700) == 0);
    try {
        Descriptor dir(openat(parent, temporary.c_str(), Path::flags));
        try {
            std::set<std::string> seen;
            for (size_t i = 0; i < hashes.size(); ++i) extract(input, dir.fd, hashes, seen);
            require(input.left() >= 1024);
            char block[512];
            while (input.left()) {
                input.take(block, sizeof(block));
                require(zero(block, sizeof(block)));
            }
            require(input.finish() == manifest.at("sha256") && fsync(dir.fd) == 0);
            require(detail::unixSeconds() < package.until);
            require(syscall(SYS_renameat2, parent, temporary.c_str(), parent, target.name.c_str(),
                            RENAME_NOREPLACE) == 0);
        } catch (...) {
            for (const auto* name : releaseNames) unlinkat(dir.fd, name, 0);
            throw;
        }
    } catch (...) {
        unlinkat(parent, temporary.c_str(), AT_REMOVEDIR);
        throw;
    }
    require(fsync(parent) == 0);
}
} // namespace bdw_update
