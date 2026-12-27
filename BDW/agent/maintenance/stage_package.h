#pragma once

#include "poll_update.h"

#include <charconv>
#include <fcntl.h>
#include <linux/fs.h>
#include <memory>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/syscall.h>
#include <unistd.h>

namespace bdw_update {

struct StageConfig {
    std::string directory;
    Key publisher;
    uint64_t maxBytes;
    uint64_t reserveBytes;
};

struct VerifiedPackage {
    Json manifest;
    uint64_t until;
};

namespace detail {
using Digest = std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)>;

inline uint64_t unixSeconds() {
    return std::chrono::duration_cast<std::chrono::seconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
}

inline uint64_t decimal(const std::string& text) {
    uint64_t value;
    const auto end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data(), end, value);
    require(parsed.ec == std::errc{} && parsed.ptr == end && std::to_string(value) == text);
    return value;
}

inline uint64_t unsignedNumber(const Json& value) {
    require(value.is_number_unsigned());
    return value.get<uint64_t>();
}

inline void checkHex(const std::string& hex, size_t bytes) {
    require(hex.size() == 2 * bytes &&
            hex.find_first_not_of("0123456789abcdef") == std::string::npos);
}

inline std::string decodeHex(const std::string& hex) {
    checkHex(hex, hex.size() / 2);
    auto digit = [](char c) { return c <= '9' ? c - '0' : c - 'a' + 10; };
    std::string bytes(hex.size() / 2, '\0');
    for (size_t i = 0; i < bytes.size(); ++i)
        bytes[i] = (digit(hex[2 * i]) << 4) | digit(hex[2 * i + 1]);
    return bytes;
}

inline void verifyPublisher(const Key& publisher, const std::string& raw, const std::string& sig) {
    std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)> key(
        EVP_PKEY_new_raw_public_key(EVP_PKEY_ED25519, nullptr, publisher.data(), publisher.size()),
        EVP_PKEY_free);
    Digest ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    require(sig.size() == 64 && ctx && key &&
            EVP_DigestVerifyInit(ctx.get(), nullptr, nullptr, nullptr, key.get()) == 1 &&
            EVP_DigestVerify(ctx.get(), reinterpret_cast<const unsigned char*>(sig.data()), sig.size(),
                             reinterpret_cast<const unsigned char*>(raw.data()), raw.size()) == 1);
}

struct Manifest {
    uint64_t bytes;
    std::string sha256;
    uint64_t until;
    Json document;
};

inline Manifest parseManifest(const std::string& raw, const Json& task, uint64_t until) {
    require(raw.size() <= 2048 && raw.find('\0') == std::string::npos);
    for (unsigned char c : raw) require(c < 128);
    // Exactly one root object and one nested components object; no duplicate names.
    std::set<std::string> keys[2];
    auto m = Json::parse(raw, [&](int depth, Json::parse_event_t event, Json& value) {
        require(depth >= 0 && depth <= 2);
        if (event == Json::parse_event_t::key)
            require(depth >= 1 && keys[depth - 1].insert(value.get<std::string>()).second);
        return true;
    });
    require(verifyReleaseSet(m) && m.size() == (m.contains("bundle_format") ? 9u : 8u) &&
            m.at("package_id") == task.at("package_id") &&
            m.at("version") == task.at("target_version") && m.at("platform") == "linux" &&
            m.at("arch") == "x86_64" && until <= unsignedNumber(m.at("expires_at")) &&
            until > unixSeconds());
    const auto& components = m.at("components");
    for (const auto& hash : components) checkHex(hash.get<std::string>(), 32);
    const auto sha = m.at("sha256").get<std::string>();
    checkHex(sha, 32);
    const auto bytes = unsignedNumber(m.at("size"));
    require(bytes > 0);
    return {bytes, sha, until, std::move(m)};
}

inline std::string single(const httplib::Response& response, const char* name) {
    require(response.get_header_value_count(name) == 1);
    return response.get_header_value(name);
}

inline Manifest authenticate(const httplib::Response& response, const std::string& requestMac,
                             const Key& key, const StageConfig& config, const Json& task,
                             const char*& phase) {
    phase = "package_headers";
    require(response.status == 200 && single(response, "Content-Type") == "application/octet-stream" &&
            !response.has_header("Content-Encoding") && !response.has_header("Content-Range"));
    const auto text = single(response, "X-BDW-Manifest");
    const auto signature = single(response, "X-BDW-Signature");
    const auto until = single(response, "X-BDW-Until");
    const auto received = single(response, "X-BDW-MAC");
    require(!text.empty() && text.size() <= 4096 && signature.size() == 128);
    phase = "package_mac";
    const auto expected = mac(key, "PACKAGE\n" + requestMac + "\n" + until + "\n" +
                                   text + "\n" + signature);
    require(received.size() == expected.size() &&
            CRYPTO_memcmp(received.data(), expected.data(), expected.size()) == 0);
    phase = "package_signature";
    const auto raw = decodeHex(text);
    verifyPublisher(config.publisher, raw, decodeHex(signature));
    phase = "package_manifest";
    const auto manifest = parseManifest(raw, task, decimal(until));
    require(manifest.bytes <= config.maxBytes);
    if (response.has_header("Transfer-Encoding")) {
        require(!response.has_header("Content-Length") &&
                single(response, "Transfer-Encoding") == "chunked");
    } else {
        require(decimal(single(response, "Content-Length")) == manifest.bytes);
    }
    return manifest;
}

// Hold the directory descriptor through publication. Never resolve a link or accept
// a server-supplied filename. Cleanup only applies to the temporary file we created.
class StagingFile {
    int dir_ = -1;
    int fd_ = -1;
    std::string temporary_;
    std::string final_;
    bool owned_ = false;
    Digest digest_{EVP_MD_CTX_new(), EVP_MD_CTX_free};
    uint64_t written_ = 0;

    void space(uint64_t bytes, uint64_t reserve) const {
        struct statvfs fs{};
        require(fstatvfs(dir_, &fs) == 0 && fs.f_frsize > 0);
        const auto available = static_cast<unsigned __int128>(fs.f_bavail) * fs.f_frsize;
        require(available >= bytes && available - bytes >= reserve);
    }

    void openDirectory(const std::string& path) {
        require(!path.empty() && path.front() == '/' && path.find('\0') == std::string::npos);
        constexpr int flags = O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW;
        dir_ = open("/", flags);
        require(dir_ >= 0);
        for (size_t i = 1; i < path.size();) {
            const auto end = path.find('/', i);
            const auto part = path.substr(i, end - i);
            if (!part.empty()) {
                require(part != "." && part != "..");
                const auto next = openat(dir_, part.c_str(), flags);
                require(next >= 0);
                close(dir_);
                dir_ = next;
            }
            if (end == std::string::npos) break;
            i = end + 1;
        }
        struct stat info{};
        require(fstat(dir_, &info) == 0 && info.st_uid == geteuid() && (info.st_mode & 077) == 0);
    }

public:
    StagingFile() = default;
    StagingFile(const StagingFile&) = delete;
    StagingFile& operator=(const StagingFile&) = delete;
    ~StagingFile() {
        if (fd_ >= 0) close(fd_);
        if (owned_) unlinkat(dir_, temporary_.c_str(), 0);
        if (dir_ >= 0) close(dir_);
    }

    void begin(const StageConfig& config, const std::string& taskId, const std::string& nonce,
               uint64_t length) {
        require(dir_ == -1 && digest_ && EVP_DigestInit_ex(digest_.get(), EVP_sha256(), nullptr) == 1);
        checkUuid(taskId);
        checkHex(nonce, 16);
        openDirectory(config.directory);
        space(length, config.reserveBytes);
        final_ = taskId + ".tar";
        struct stat info{};
        require(fstatat(dir_, final_.c_str(), &info, AT_SYMLINK_NOFOLLOW) == -1 && errno == ENOENT);
        temporary_ = "." + nonce + ".part";
        fd_ = openat(dir_, temporary_.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
        require(fd_ >= 0);
        owned_ = true;
        require(fchmod(fd_, 0600) == 0);
    }

    bool append(const char* data, size_t size, uint64_t length) {
        if (fd_ < 0 || size > length - written_ || EVP_DigestUpdate(digest_.get(), data, size) != 1)
            return false;
        while (size > 0) {
            const auto n = write(fd_, data, size);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) return false;
            size -= n;
            data += n;
            written_ += n;
        }
        return true;
    }

    void publish(const Manifest& manifest, uint64_t reserve) {
        unsigned char digest[EVP_MAX_MD_SIZE];
        unsigned int count = 0;
        require(written_ == manifest.bytes && EVP_DigestFinal_ex(digest_.get(), digest, &count) == 1 &&
                count == 32 && encodeHex(digest, count) == manifest.sha256);
        require(fsync(fd_) == 0);
        const auto closed = close(fd_);
        fd_ = -1;
        require(closed == 0);
        space(0, reserve);
        require(unixSeconds() < manifest.until);
        require(syscall(SYS_renameat2, dir_, temporary_.c_str(), dir_, final_.c_str(),
                        RENAME_NOREPLACE) == 0);
        owned_ = false;
    }
};
} // namespace detail

// Only a successful pollUpdate supplies a task. This function never opens the tar.
inline VerifiedPackage stagePackage(httplib::Client& client, const Key& key, const Json& task,
                                    const StageConfig& config, const char*& phase,
                                    const std::string& running = CLIENT_VERSION) {
    using detail::require;
    const auto taskId = task.at("task_id").get<std::string>();
    const auto agent = task.at("agent_guid").get<std::string>();
    detail::checkUuid(taskId);
    detail::checkId(agent, 100);
    require(task.at("state") == "claimed" && task.at("from_version") == running);
    const auto path = "/AgentUpdate/" + taskId + "/package";
    unsigned char random[16];
    require(RAND_bytes(random, sizeof(random)) == 1);
    const auto nonce = detail::encodeHex(random, sizeof(random));
    const auto time = std::to_string(detail::unixSeconds());
    const auto mac = detail::mac(key, "GET\n" + path + "\n" + agent + "\n" + time + "\n" + nonce);
    const httplib::Headers headers{{"X-BDW-Agent", agent}, {"X-BDW-Time", time},
                                   {"X-BDW-Nonce", nonce}, {"X-BDW-MAC", mac}};
    client.set_follow_location(false);
    client.set_decompress(false);
    detail::StagingFile file;
    std::optional<detail::Manifest> manifest;
    size_t headerCount = 0;
    phase = "package_request";
    auto response = client.Get(path, headers, [&](const httplib::Response& res) {
        try {
            headerCount = res.headers.size();
            manifest = detail::authenticate(res, mac, key, config, task, phase);
            phase = "package_storage";
            file.begin(config, taskId, nonce, manifest->bytes);
            phase = "package_stream";
            return true;
        } catch (...) {
            return false;
        }
    }, [&](const char* data, size_t size) {
        return manifest && detail::unixSeconds() < manifest->until &&
               file.append(data, size, manifest->bytes);
    });
    // cpp-httplib appends HTTP trailers to headers; reject late amendments.
    require(response && response->status == 200 && manifest && response->headers.size() == headerCount);
    phase = "package_verify";
    file.publish(*manifest, config.reserveBytes);
    return {std::move(manifest->document), manifest->until};
}
} // namespace bdw_update
