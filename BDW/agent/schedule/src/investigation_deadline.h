#pragma once

#include <cerrno>
#include <chrono>
#include <climits>
#include <csignal>
#include <cstdint>
#include <fcntl.h>
#include <dirent.h>
#include <poll.h>
#include <stdexcept>
#include <string>
#include <sys/eventfd.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

namespace bdw_inv {
using Deadline = std::chrono::steady_clock::time_point;

class CollectionTimeout : public std::runtime_error {
public:
    CollectionTimeout() : std::runtime_error("investigation collection timed out") {}
};

namespace detail {
inline int remainingMillis(Deadline deadline) {
    const auto now = std::chrono::steady_clock::now();
    if (now >= deadline) {
        throw CollectionTimeout();
    }
    const auto remaining = std::chrono::ceil<std::chrono::milliseconds>(deadline - now);
    return remaining.count() > INT_MAX ? INT_MAX : static_cast<int>(remaining.count());
}

struct Pipe {
    int ends[2]{-1, -1};

    Pipe() {
        if (pipe2(ends, O_CLOEXEC) < 0) {
            throw std::runtime_error("cannot create collection pipe");
        }
    }

    Pipe(const Pipe &) = delete;
    Pipe &operator=(const Pipe &) = delete;

    ~Pipe() {
        closeEnd(0);
        closeEnd(1);
    }

    void closeEnd(int index) {
        if (ends[index] >= 0) {
            close(ends[index]);
            ends[index] = -1;
        }
    }
};

// This single-threaded supervisor has no children outside the current collection.
// Do not reap while reading the list, so these PIDs cannot be recycled mid-scan.
inline void stopAdoptedChildren() {
    const int fd = open("/proc/thread-self/children", O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return;
    }
    char buffer[1024];
    const ssize_t count = read(fd, buffer, sizeof(buffer));
    close(fd);
    pid_t child = 0;
    for (ssize_t i = 0; i < count; ++i) {
        if (buffer[i] >= '0' && buffer[i] <= '9') {
            child = child * 10 + (buffer[i] - '0');
        } else {
            if (child > 0) {
                kill(child, SIGKILL);
            }
            child = 0;
        }
    }
}

inline void cancelCollection(pid_t leader) {
    if (leader > 0) {
        kill(-leader, SIGKILL);
    }
    // A stage that changed groups can be adopted only after its parent exits.
    // Bound cleanup even if a process cannot immediately respond to SIGKILL.
    timespec start{};
    if (clock_gettime(CLOCK_MONOTONIC, &start) < 0) {
        stopAdoptedChildren();
        return;
    }
    for (;;) {
        const pid_t child = waitpid(-1, nullptr, WNOHANG);
        if (child < 0 && errno != EINTR) {
            return;
        }
        if (child == 0) {
            stopAdoptedChildren();
            poll(nullptr, 0, 2);
        }
        timespec now{};
        if (clock_gettime(CLOCK_MONOTONIC, &now) < 0) {
            return;
        }
        const auto elapsedNs = (now.tv_sec - start.tv_sec) * 1000000000L + now.tv_nsec - start.tv_nsec;
        if (elapsedNs >= 250000000L) {
            return;
        }
    }
}

inline void closeInheritedDescriptors(long fdLimit) {
#if defined(__GLIBC_PREREQ)
#if __GLIBC_PREREQ(2, 34)
    if (close_range(4, UINT_MAX, 0) == 0) {
        return;
    }
#endif
#if __GLIBC_PREREQ(2, 30)
    // Some containers do not support close_range. Inspect only this child's
    // descriptors instead of walking an entire high descriptor limit.
    const int list = open("/proc/self/fd", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (list >= 0) {
        alignas(dirent64) char buffer[4096];
        for (;;) {
            const auto bytes = getdents64(list, buffer, sizeof(buffer));
            if (bytes < 0 && errno == EINTR) continue;
            if (bytes <= 0) {
                close(list);
                if (bytes == 0) return;
                break;
            }
            for (ssize_t offset = 0; offset < bytes;) {
                const auto *entry = reinterpret_cast<const dirent64 *>(buffer + offset);
                offset += entry->d_reclen;
                int fd = 0;
                const char *c = entry->d_name;
                for (; *c >= '0' && *c <= '9'; ++c) fd = fd * 10 + (*c - '0');
                if (!*c && fd >= 4 && fd != list) close(fd);
            }
        }
    }
#endif
#endif
    for (long fd = 4; fd < fdLimit && fd <= INT_MAX; ++fd) {
        close(fd);
    }
}

// Only this collector's supervisor adopts orphaned pipeline stages. After fork
// the supervisor and its child use system calls and stack locals only.
[[noreturn]] inline void supervise(const char *command, int output, int cancel, long fdLimit, pid_t owner) {
    // The supervisor must not retain another task's pipe writers or file locks.
    if (dup2(output, STDOUT_FILENO) < 0 || dup2(cancel, 3) < 0 ||
        fcntl(STDOUT_FILENO, F_SETFD, 0) < 0 || fcntl(3, F_SETFD, FD_CLOEXEC) < 0) {
        _exit(1);
    }
    if (output == STDERR_FILENO || cancel == STDERR_FILENO) {
        close(STDERR_FILENO);
    }
    closeInheritedDescriptors(fdLimit);
    if (prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) < 0) {
        _exit(1);
    }
    if (getppid() != owner) _exit(1);
    const pid_t leader = fork();
    if (leader < 0) {
        _exit(1);
    }
    if (leader == 0) {
        if (setpgid(0, 0) < 0) {
            _exit(127);
        }
        execl("/bin/sh", "sh", "-c", command, static_cast<char *>(nullptr));
        _exit(127);
    }

    // Establish the group even when cancellation races the child's first instruction.
    if (setpgid(leader, leader) < 0 && errno != EACCES && errno != ESRCH) {
        kill(leader, SIGKILL);
    }
    int result = 1;
    bool leaderReaped = false;
    pollfd stop{3, POLLIN, 0};
    for (;;) {
        int status = 0;
        const pid_t child = waitpid(-1, &status, WNOHANG);
        if (child < 0 && errno == ECHILD) {
            _exit(result);
        }
        if (child == leader) {
            leaderReaped = true;
            // Distinguish nonzero text-producing commands from supervisor/exec failures.
            if (WIFEXITED(status) && WEXITSTATUS(status) != 127)
                result = WEXITSTATUS(status) == 0 ? 0 : 2;
        }
        if (child > 0 || (child < 0 && errno == EINTR)) {
            continue;
        }
        const int ready = child < 0 ? -1 : poll(&stop, 1, 5);
        // SIGTERM or an unexpected scheduler exit can bypass the C++ destructor.
        if (getppid() != owner || ready > 0 || (ready < 0 && errno != EINTR)) {
            cancelCollection(leaderReaped ? 0 : leader);
            _exit(1);
        }
    }
}

class Collection {
public:
    explicit Collection(const char *command, Deadline deadline) {
        const long fdLimit = sysconf(_SC_OPEN_MAX);
        if (fdLimit < 0) {
            throw std::runtime_error("cannot determine collection descriptor limit");
        }
        Pipe output;

        const int flags = fcntl(output.ends[0], F_GETFL);
        if (flags < 0 || fcntl(output.ends[0], F_SETFL, flags | O_NONBLOCK) < 0) {
            throw std::runtime_error("cannot set collection pipe nonblocking");
        }
        remainingMillis(deadline);
        // An explicit wakeup works even when another fork temporarily holds a copy.
        cancel_ = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
        if (cancel_ < 0) {
            throw std::runtime_error("cannot create collection cancellation event");
        }
        const pid_t owner = getpid();
        supervisor_ = fork();
        if (supervisor_ < 0) {
            close(cancel_);
            throw std::runtime_error("cannot start investigation collection");
        }
        if (supervisor_ == 0) {
            close(output.ends[0]);
            supervise(command, output.ends[1], cancel_, fdLimit, owner);
        }
        reader_ = output.ends[0];
        output.ends[0] = -1;
    }

    Collection(const Collection &) = delete;
    Collection &operator=(const Collection &) = delete;

    ~Collection() {
        if (supervisor_ > 0) {
            const std::uint64_t stop = 1;
            while (write(cancel_, &stop, sizeof(stop)) < 0 && errno == EINTR) {}
            reap();
        }
        close(cancel_);
        close(reader_);
    }

    std::string read(Deadline deadline, bool *exitedZero = nullptr,
                     std::size_t maxBytes = std::string::npos) {
        if (exitedZero) *exitedZero = false;
        std::string text;
        pollfd output{reader_, POLLIN, 0};
        for (;;) {
            const int ready = poll(&output, 1, remainingMillis(deadline));
            if (ready == 0 || (ready < 0 && errno == EINTR)) {
                continue;
            }
            if (ready < 0 || (output.revents & (POLLERR | POLLNVAL))) {
                throw std::runtime_error("collection pipe poll failed");
            }
            char buffer[4096];
            const ssize_t size = ::read(reader_, buffer, sizeof(buffer));
            if (size > 0) {
                // Oversized optional evidence is discarded and the destructor cancels the producer.
                if (static_cast<std::size_t>(size) > maxBytes - text.size()) return {};
                text.append(buffer, static_cast<std::size_t>(size));
                continue;
            }
            if (size == 0) {
                break;
            }
            if (errno != EAGAIN && errno != EINTR) {
                throw std::runtime_error("collection pipe read failed");
            }
        }
        // The supervisor holds the writer until all pipeline stages have been reaped.
        const int status = reap();
        remainingMillis(deadline);
        if (status < 0 || !WIFEXITED(status))
            throw std::runtime_error("investigation collection failed");
        if (exitedZero) {
            *exitedZero = WEXITSTATUS(status) == 0;
        } else if (WEXITSTATUS(status) != 0 && WEXITSTATUS(status) != 2) {
            // Ordinary investigations historically retain output on normal nonzero exits.
            throw std::runtime_error("investigation collection failed");
        }
        return text;
    }

private:
    int reap() {
        int status = -1;
        pid_t child;
        do {
            child = waitpid(supervisor_, &status, 0);
        } while (child < 0 && errno == EINTR);
        supervisor_ = -1;
        return child < 0 ? -1 : status;
    }

    pid_t supervisor_ = -1;
    int reader_ = -1;
    int cancel_ = -1;
};
} // namespace detail

// Only the existing ordinary investigation collectors use this path.
inline std::string collectUntil(const std::string &source, Deadline deadline) {
    detail::remainingMillis(deadline);
    // exec_by_cpp replaces the first %s with its default empty argument.
    std::string command = source;
    const auto placeholder = command.find("%s");
    if (placeholder != std::string::npos) {
        command.erase(placeholder, 2);
    }
    detail::Collection collection(command.c_str(), deadline);
    return collection.read(deadline);
}
} // namespace bdw_inv
