#pragma once

#include "../../client/src/client_shutdown.h"

#include <atomic>
#include <csignal>
#include <optional>

class ScheduleExit {
public:
    bool install() {
        // A caught signal resets to its default on exec. Leave EPIPE to the writer.
        return std::signal(SIGPIPE, [](int) {}) != SIG_ERR && stop.install();
    }

    // Preserve the zero-based value used in the existing traffic log.
    std::optional<unsigned> trafficCheck() {
        const unsigned previous = traffic_.fetch_add(1, std::memory_order_relaxed);
        if ((previous + 1) % 812 != 0) return std::nullopt;
        return previous;
    }

    void requestRestart() {
        result_.store(10);
        stop.request();
    }

    int result() const { return result_.load(); }

    bdw_runtime::StopNotification stop;

private:
    std::atomic<unsigned> traffic_{0};
    std::atomic<int> result_{0};
};

// The main thread installs the notification before arming timers. Callbacks may
// access this state only while holding a token, and shutdown drains them first.
inline ScheduleExit &scheduleExit() {
    static ScheduleExit state;
    return state;
}
