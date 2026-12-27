#pragma once

#include <atomic>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <sys/eventfd.h>
#include <sys/stat.h>
#include <unistd.h>

namespace bdw_runtime {

// One process-wide notifier. None of the waiters consume the event: a stop
// remains visible to a worker which begins waiting after the signal.
class StopNotification {
    static_assert(std::atomic<int>::is_always_lock_free);
    inline static std::atomic<int> active_{-1};
    int fd_ = -1;
    struct sigaction old_term_{}, old_int_{};
    bool installed_ = false;

    static void notify(int) noexcept {
        const int saved = errno;
        const int fd = active_.load(std::memory_order_relaxed);
        if (fd >= 0) {
            const std::uint64_t value = 1;
            while (::write(fd, &value, sizeof value) < 0 && errno == EINTR) {}
        }
        errno = saved;
    }

public:
    StopNotification() = default;
    StopNotification(const StopNotification&) = delete;
    StopNotification& operator=(const StopNotification&) = delete;

    bool install() noexcept {
        if (installed_) return true;
        fd_ = ::eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
        if (fd_ < 0) return false;
        int empty = -1;
        if (!active_.compare_exchange_strong(empty, fd_)) {
            ::close(fd_);
            fd_ = -1;
            return false;
        }
        struct sigaction action{};
        action.sa_handler = &notify;
        action.sa_flags = SA_RESTART;
        ::sigemptyset(&action.sa_mask);
        ::sigaddset(&action.sa_mask, SIGTERM);
        ::sigaddset(&action.sa_mask, SIGINT);
        if (::sigaction(SIGTERM, &action, &old_term_) == 0) {
            if (::sigaction(SIGINT, &action, &old_int_) == 0) {
                installed_ = true;
                return true;
            }
            ::sigaction(SIGTERM, &old_term_, nullptr);
        }
        active_.store(-1);
        ::close(fd_);
        fd_ = -1;
        return false;
    }

    int fd() const noexcept { return fd_; }
    void request() const noexcept {
        if (installed_) notify(0);
    }

    // The main thread owns this object and joins all users before destruction.
    ~StopNotification() {
        if (installed_) {
            ::sigaction(SIGINT, &old_int_, nullptr);
            ::sigaction(SIGTERM, &old_term_, nullptr);
            active_.store(-1);
            ::close(fd_);
        }
    }
};

class ClientPid {
    int fd_;
    const char* path_;

public:
    ClientPid(int fd, const char* path) noexcept : fd_(fd), path_(path) {}
    ClientPid(const ClientPid&) = delete;
    ClientPid& operator=(const ClientPid&) = delete;

    ~ClientPid() {
        if (fd_ < 0) return;
        struct stat locked{}, current{};
        if (::fstat(fd_, &locked) == 0 && ::lstat(path_, &current) == 0 &&
            locked.st_dev == current.st_dev && locked.st_ino == current.st_ino) {
            if (::unlink(path_) != 0 && errno != ENOENT) {
                ::perror("Cannot remove client PID file");
            }
        }
        ::close(fd_);
    }
};

} // namespace bdw_runtime
