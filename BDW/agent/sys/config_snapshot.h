#pragma once
#include <cerrno>
#include <fcntl.h>
#include <fstream>
#include <string>
#include <sys/file.h>
#include <unistd.h>

namespace confid_ {

// The inode changes on rename. All participants lock the stable install directory.
class ConfigFileLock {
public:
    enum class Access { Read, Write };
    ConfigFileLock(const std::string& path, Access access) {
        if (path.empty() || path.find('\0') != std::string::npos) return;
        const auto end = path.rfind('/');
        const auto dir = end == std::string::npos ? std::string(".") : path.substr(0, end + 1);
        fd_ = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (fd_ < 0) return;
        const int mode = access == Access::Read ? LOCK_SH : LOCK_EX;
        while (::flock(fd_, mode) < 0) {
            if (errno == EINTR) continue;
            ::close(fd_);
            fd_ = -1;
            return;
        }
    }
    ConfigFileLock(const ConfigFileLock&) = delete;
    ConfigFileLock& operator=(const ConfigFileLock&) = delete;
    explicit operator bool() const noexcept { return fd_ >= 0; }
    ~ConfigFileLock() {
        if (fd_ >= 0) {
            ::flock(fd_, LOCK_UN);
            ::close(fd_);
        }
    }
private:
    int fd_ = -1;
};

// Parse and compile only after releasing the shared lock.
inline bool readConfigSnapshot(const std::string& path, std::string& target) {
    ConfigFileLock lock(path, ConfigFileLock::Access::Read);
    if (!lock) return false;
    std::ifstream input(path, std::ios::binary);
    if (!input) {
        return false;
    }
    std::string content;
    char buffer[8192];
    while (input.read(buffer, sizeof(buffer)) || input.gcount() > 0) {
        content.append(buffer, static_cast<std::size_t>(input.gcount()));
    }
    if (input.bad() || !input.eof() || content.empty() || content.find('\0') != std::string::npos) {
        return false;
    }
    target.swap(content);
    return true;
}

} // namespace confid_
