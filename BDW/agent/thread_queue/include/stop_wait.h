#ifndef BDW_RUNTIME_STOP_WAIT_H
#define BDW_RUNTIME_STOP_WAIT_H

#include <cerrno>
#include <chrono>
#include <poll.h>

namespace bdw_runtime {

// The stop descriptor stays readable for every waiter. A negative poll slot is ignored.
inline bool wait_readable(int fd, int stop_fd) {
    if (fd < 0 || stop_fd < -1) {
        return false;
    }
    pollfd fds[] = {{stop_fd, POLLIN, 0}, {fd, POLLIN, 0}};
    int result;
    do {
        result = ::poll(fds, 2, -1);
    } while (result < 0 && errno == EINTR);

    return result > 0 && fds[0].revents == 0 && fds[1].revents == POLLIN;
}

// A timeout is the only outcome that allows the caller to continue.
inline bool wait_for_stop(int stop_fd, int timeout_ms) {
    if (stop_fd < -1 || timeout_ms < -1) {
        return true;
    }
    pollfd stop{stop_fd, POLLIN, 0};
    using Clock = std::chrono::steady_clock;
    using Milliseconds = std::chrono::milliseconds;
    const auto deadline = Clock::now() + Milliseconds(timeout_ms);
    for (;;) {
        const int result = ::poll(&stop, 1, timeout_ms);
        if (result >= 0 || errno != EINTR) {
            return result != 0;
        }
        if (timeout_ms > 0) {
            const auto remaining = std::chrono::ceil<Milliseconds>(deadline - Clock::now());
            timeout_ms = remaining.count() > 0 ? static_cast<int>(remaining.count()) : 0;
        }
    }
}

} // namespace bdw_runtime

#endif // BDW_RUNTIME_STOP_WAIT_H
