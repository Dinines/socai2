#include "periodic_queue.h"
#include "periodic_timers.h"
#include "schedule_callback_gate.h"

#include <array>
#include <chrono>
#include <condition_variable>
#include <future>
#include <iostream>
#include <map>
#include <mutex>
#include <thread>
#include <vector>

namespace {
bool concurrent_same_index() {
    PeriodicQueue queue;
    constexpr int attempts = 1000;
    std::array<std::future<int>, 4> producers;
    std::promise<void> start;
    const auto gate = start.get_future().share();
    for (auto &producer : producers) {
        producer = std::async(std::launch::async, [&] {
            gate.wait();
            int accepted = 0;
            for (int i = 0; i < attempts; ++i) {
                if (queue.push(9)) {
                    ++accepted;
                }
            }
            return accepted;
        });
    }
    start.set_value();
    int accepted = 0;
    for (auto &producer : producers) {
        accepted += producer.get();
    }
    queue.close();
    if (accepted != 1 || queue.wait_and_pop() != 9 || queue.wait_and_pop()) {
        return false;
    }
    const auto counts = queue.counters();
    return counts.accepted == 1 && counts.popped == 1 &&
           counts.merged == producers.size() * attempts - 1;
}

bool fifo_and_requeue() {
    PeriodicQueue queue;
    constexpr std::array<int, 10> order{8, 1, 10, 9, 3, 4, 2, 5, 7, 6};
    if (queue.push(0) || queue.push(11)) {
        return false;
    }
    for (const int index : order) {
        if (!queue.push(index) || queue.push(index)) {
            return false;
        }
    }
    if (queue.wait_and_pop() != order.front() || !queue.push(order.front()) ||
        queue.push(order.front())) {
        return false;
    }
    queue.close();
    queue.close();
    if (queue.push(8) || queue.push(0)) {
        return false;
    }
    for (std::size_t i = 1; i < order.size(); ++i) {
        if (queue.wait_and_pop() != order[i]) {
            return false;
        }
    }
    if (queue.wait_and_pop() != order.front() || queue.wait_and_pop()) {
        return false;
    }
    const auto counts = queue.counters();
    return counts.accepted == 11 && counts.popped == 11 && counts.merged == 11 &&
           counts.rejected_invalid == 2 && counts.rejected_closed == 2;
}

bool wake_on_close() {
    PeriodicQueue queue;
    std::promise<void> started;
    auto waiter = std::async(std::launch::async, [&] {
        started.set_value();
        return queue.wait_and_pop();
    });
    started.get_future().wait();
    const bool blocked = waiter.wait_for(std::chrono::milliseconds(20)) ==
                         std::future_status::timeout;
    queue.close();
    return blocked && !waiter.get() && queue.counters().popped == 0;
}

// Exercise actual POSIX timers. The wrappers capture handles and fail only the requested operation.
struct TimerProbe {
    std::array<timer_t, 11> handles{};
    std::array<int, 11> creations{};
    std::array<int, 11> settings{};
    int fail_create = 0;
    int fail_set = 0;
    std::mutex mutex;
    std::condition_variable fired;
    std::array<int, 11> ticks{};
    PeriodicQueue queue;
} probe;

int create_timer(clockid_t clock, sigevent *event, timer_t *handle) noexcept {
    const int index = event->sigev_value.sival_int;
    ++probe.creations[index];
    if (index == probe.fail_create) {
        return -1;
    }
    const int result = timer_create(clock, event, handle);
    if (result == 0) {
        probe.handles[index] = *handle;
    }
    return result;
}

int set_timer(timer_t handle, int flags, const itimerspec *next, itimerspec *previous) noexcept {
    const auto found = std::find(probe.handles.begin() + 1, probe.handles.end(), handle);
    const int index = static_cast<int>(found - probe.handles.begin());
    if (found == probe.handles.end() || index == probe.fail_set) {
        return -1;
    }
    ++probe.settings[index];
    return timer_settime(handle, flags, next, previous);
}

void record_tick(sigval value) {
    const int index = value.sival_int;
    std::lock_guard<std::mutex> lock(probe.mutex);
    probe.queue.push(index);
    ++probe.ticks[index];
    probe.fired.notify_one();
}

bool armed(int index, int seconds, int first_seconds) {
    itimerspec current{};
    return timer_gettime(probe.handles[index], &current) == 0 &&
           current.it_interval.tv_sec == seconds && current.it_interval.tv_nsec == 0 &&
           current.it_value.tv_sec >= first_seconds - 1 && current.it_value.tv_sec <= first_seconds;
}

bool timer_updates() {
    PeriodicTimers timers(record_tick, create_timer, set_timer);
    std::map<int, int> intervals{{1, 30}, {2, 60}, {3, 40}, {4, 50}, {5, 50},
                                 {6, 50}, {7, 50}, {8, 10}, {9, 5}, {10, 0}};
    probe.fail_create = 2;
    probe.fail_set = 3;
    if (timers.apply(intervals) != std::vector<int>{2, 3}) {
        return false;
    }
    probe.fail_create = 0;
    probe.fail_set = 0;
    if (!timers.apply(intervals).empty() || probe.creations[2] != 2 || probe.creations[3] != 1) {
        return false;
    }
    for (const auto &[index, seconds] : intervals) {
        if (probe.settings[index] != 1 || !armed(index, seconds, 20)) {
            return false;
        }
    }

    intervals[2] = 0;
    intervals[3] = 1;
    for (int index = 4; index <= 7; ++index) {
        intervals[index] = 4;
    }
    probe.fail_set = 3;
    if (timers.apply(intervals) != std::vector<int>{3} || !armed(3, 40, 20) || !armed(2, 0, 20)) {
        return false;
    }
    probe.fail_set = 0;
    if (!timers.apply(intervals).empty() || !timers.apply(intervals).empty()) {
        return false;
    }
    for (const auto &[index, seconds] : intervals) {
        const bool changed = index >= 2 && index <= 7;
        const int first_seconds = changed && seconds > 0 ? seconds : 20;
        if (probe.settings[index] != (changed ? 2 : 1) || !armed(index, seconds, first_seconds)) {
            return false;
        }
    }

    std::unique_lock<std::mutex> lock(probe.mutex);
    if (!probe.fired.wait_for(lock, std::chrono::seconds(3), [] { return probe.ticks[3] >= 2; })) {
        return false;
    }
    intervals[3] = 0;
    if (!timers.apply(intervals).empty() || !armed(3, 0, 20)) {
        return false;
    }
    probe.queue.close();
    return probe.queue.wait_and_pop() == 3 && !probe.queue.wait_and_pop() &&
           probe.queue.counters().merged >= 1;
}
int deletions = 0;

int delete_timer(timer_t handle) noexcept {
    const int result = timer_delete(handle);
    if (result == 0) {
        ++deletions;
    }
    return result;
}

bool timer_cleanup() {
    {
        PeriodicTimers timers(record_tick, timer_create, timer_settime, delete_timer);
        if (!timers.apply({{1, 60}, {10, 0}}).empty()) {
            return false;
        }
        timers.stop();
        timers.stop();
        if (deletions != 2 || !timers.apply({{1, 60}}).empty()) {
            return false;
        }
    }
    return deletions == 3;
}

bool callback_shutdown() {
    auto &gate = scheduleCallbackGate();
    std::future<void> closing;
    bool blocked = false;
    {
        const auto active = gate.tryEnter();
        if (!active) {
            return false;
        }
        closing = std::async(std::launch::async, [&] { gate.close(); });
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(2);
        while (std::chrono::steady_clock::now() < deadline) {
            if (!gate.tryEnter()) {
                blocked = closing.wait_for(std::chrono::milliseconds(20)) ==
                          std::future_status::timeout;
                break;
            }
            std::this_thread::yield();
        }
    }
    closing.get();
    gate.close();
    return blocked && !scheduleCallbackGate().tryEnter();
}
} // namespace

int main() {
    if (!concurrent_same_index()) {
        return 1;
    }
    if (!fifo_and_requeue()) {
        return 2;
    }
    if (!wake_on_close()) {
        return 3;
    }
    if (!timer_updates()) {
        return 4;
    }
    if (!timer_cleanup()) {
        return 5;
    }
    if (!callback_shutdown()) {
        return 6;
    }
    std::cout << "PASS schedule_callback_gate\n";
    std::cout << "PASS periodic_timers\n";
    std::cout << "PASS periodic\n";
    return 0;
}
