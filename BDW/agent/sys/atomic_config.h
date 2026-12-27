#ifndef BDW_ATOMIC_CONFIG_H
#define BDW_ATOMIC_CONFIG_H

#include "config_snapshot.h"
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace confid_ {

    inline bool replaceConfigFile(const std::string &path, const std::string &contents) {
        ConfigFileLock lock(path, ConfigFileLock::Access::Write);
        if (!lock) return false;
        struct stat original{};
        if (path.find('\0') != std::string::npos || lstat(path.c_str(), &original) != 0 ||
            !S_ISREG(original.st_mode) || original.st_nlink != 1) {
            return false;
        }

        std::string temporary = path + ".tmp.XXXXXX";
        const int fd = mkostemp(temporary.data(), O_CLOEXEC);
        if (fd < 0) {
            return false;
        }

        size_t offset = 0;
        while (offset < contents.size()) {
            const ssize_t written = write(fd, contents.data() + offset, contents.size() - offset);
            if (written < 0 && errno == EINTR) {
                continue;
            }
            if (written <= 0) {
                break;
            }
            offset += static_cast<size_t>(written);
        }

        struct stat staged{};
        const mode_t mode = original.st_mode & 07777;
        bool ready = offset == contents.size() && fstat(fd, &staged) == 0;
        if (ready && (staged.st_uid != original.st_uid || staged.st_gid != original.st_gid)) {
            ready = fchown(fd, original.st_uid, original.st_gid) == 0;
        }
        ready = ready && fchmod(fd, mode) == 0 && fstat(fd, &staged) == 0 &&
                staged.st_uid == original.st_uid && staged.st_gid == original.st_gid &&
                (staged.st_mode & 07777) == mode && fsync(fd) == 0;
        if (close(fd) != 0) {
            ready = false;
        }

        struct stat current{};
        if (ready && lstat(path.c_str(), &current) == 0 &&
            current.st_dev == original.st_dev && current.st_ino == original.st_ino &&
            current.st_nlink == 1 && rename(temporary.c_str(), path.c_str()) == 0) {
            return true;
        }

        while (unlink(temporary.c_str()) != 0 && errno == EINTR) {
        }
        return false;
    }
}

#endif // BDW_ATOMIC_CONFIG_H
