#ifndef BDW_RUNTIME_PERIODIC_WORKER_H
#define BDW_RUNTIME_PERIODIC_WORKER_H

#include <cerrno>
#include <cstdint>
#include <exception>
#include <sys/timerfd.h>
#include <unistd.h>

#include "spdlog/logger.h"
#include "stop_wait.h"

namespace bdw_runtime {

// Run on the caller's thread. Only the timer belongs to this worker.
template <typename Callback>
void run_periodic(int stop_fd, int first_seconds, int first_nanoseconds,
                  int interval_seconds, Callback callback, spdlog::logger& logger) {
    if (stop_fd < 0 || first_seconds < 0 || first_nanoseconds < 0 ||
        first_nanoseconds >= 1000000000 || interval_seconds < 0 ||
        (first_seconds == 0 && first_nanoseconds == 0)) {
        logger.error("Invalid periodic worker descriptor or timer settings");
        return;
    }
    if (wait_for_stop(stop_fd, 0)) {
        return;
    }

    const int fd = ::timerfd_create(CLOCK_REALTIME, TFD_CLOEXEC | TFD_NONBLOCK);
    if (fd < 0) {
        logger.error("timerfd_create failed, errno {}", errno);
        return;
    }
    struct TimerFd {
        int fd;
        ~TimerFd() { ::close(fd); }
    } timer{fd};

    itimerspec schedule{};
    schedule.it_value.tv_sec = first_seconds;
    schedule.it_value.tv_nsec = first_nanoseconds;
    schedule.it_interval.tv_sec = interval_seconds;
    if (::timerfd_settime(fd, 0, &schedule, nullptr) < 0) {
        logger.error("timerfd_settime failed, errno {}", errno);
        return;
    }

    while (wait_readable(fd, stop_fd)) {
        // Retain each elapsed tick while running, without concurrent use of the callback.
        std::uint64_t expirations;
        const ssize_t bytes = ::read(fd, &expirations, sizeof(expirations));
        if (bytes < 0 && (errno == EINTR || errno == EAGAIN)) {
            continue;
        }
        if (bytes != static_cast<ssize_t>(sizeof(expirations))) {
            logger.error("timerfd read failed, errno {}", bytes < 0 ? errno : 0);
            return;
        }
        for (std::uint64_t i = 0; i < expirations; ++i) {
            if (wait_for_stop(stop_fd, 0)) return;
            try {
                callback();
            } catch (...) {
                logger.error("Periodic callback failed");
            }
        }
        if (interval_seconds == 0) {
            return;
        }
    }
}

} // namespace bdw_runtime

#endif // BDW_RUNTIME_PERIODIC_WORKER_H
