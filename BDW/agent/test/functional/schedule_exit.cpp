#include "schedule_exit.h"
#include "schedule_shutdown.h"

#include <chrono>
#include <csignal>
#include <future>

using namespace std::chrono_literals;

namespace {
struct Entry {
    bool closed = false;
    void close() { closed = true; }
};

bool normalSignal(int signal) {
    ScheduleExit state;
    if (!state.install()) return false;
    if (std::raise(SIGPIPE) != 0 || bdw_runtime::wait_for_stop(state.stop.fd(), 0)) return false;
    return std::raise(signal) == 0 && bdw_runtime::wait_for_stop(state.stop.fd(), 0)
           && state.result() == 0;
}

bool trafficCount(ScheduleExit &state) {
    for (unsigned firing = 1; firing <= 1624; ++firing) {
        const auto check = state.trafficCheck();
        if (firing == 812 || firing == 1624) {
            if (!check || *check != firing - 1) return false;
        } else if (check) {
            return false;
        }
    }
    // A count alone is insufficient. The production callback has other prerequisites.
    return state.result() == 0 && !bdw_runtime::wait_for_stop(state.stop.fd(), 0);
}

bool regularExit() {
    auto &state = scheduleExit();
    if (!state.install() || !trafficCount(state)) return false;
    Entry investigations, reports;
    PeriodicQueue queue;
    ScheduleStopWaiter waiter(state.stop, queue, investigations, reports);
    std::promise<void> notified, release;
    auto done = release.get_future();
    auto callback = std::async(std::launch::async, [&] {
        const auto token = scheduleCallbackGate().tryEnter();
        if (token) {
            state.requestRestart();
            state.requestRestart();
        }
        notified.set_value();
        done.wait();
        return static_cast<bool>(token);
    });
    notified.get_future().wait();
    const bool stopped = bdw_runtime::wait_for_stop(state.stop.fd(), 0);
    const bool woke = stopped && !queue.wait_and_pop();
    auto joined = std::async(std::launch::async, [&] { waiter.join(); });
    const bool waited = joined.wait_for(50ms) == std::future_status::timeout;
    release.set_value();
    const bool entered = callback.get();
    joined.get();
    waiter.join();
    return entered && woke && waited && investigations.closed && reports.closed
           && !queue.push(8) && !scheduleCallbackGate().tryEnter() && state.result() == 10;
}
} // namespace

int main() {
    if (!normalSignal(SIGTERM)) return 1;
    if (!normalSignal(SIGINT)) return 2;
    if (!regularExit()) return 3;
    return 0;
}
