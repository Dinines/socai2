#pragma once

#include <array>
#include <map>
#include <optional>
#include <signal.h>
#include <time.h>
#include <vector>

// Only the scheduler thread owns the timers. Callbacks receive the task number by value.
class PeriodicTimers {
public:
    using Callback = void (*)(sigval);

    explicit PeriodicTimers(Callback callback, decltype(&timer_create) create = timer_create,
                            decltype(&timer_settime) set = timer_settime,
                            decltype(&timer_delete) destroy = timer_delete)
        : callback_(callback), create_(create), set_(set), destroy_(destroy) {}

    PeriodicTimers(const PeriodicTimers &) = delete;
    PeriodicTimers &operator=(const PeriodicTimers &) = delete;

    ~PeriodicTimers() {
        stop();
    }

    void stop() {
        for (auto &slot : slots_) {
            if (slot.handle) {
                destroy_(*slot.handle);
            }
            slot = {};
        }
    }

    // Remember only successfully installed periods. A failed update remains eligible for retry.
    std::vector<int> apply(const std::map<int, int> &intervals) {
        std::vector<int> failed;
        for (const auto &[index, seconds] : intervals) {
            if (index < 1 || index > static_cast<int>(slots_.size()) || seconds < 0) {
                failed.push_back(index);
                continue;
            }
            auto &slot = slots_[index - 1];
            if (slot.interval == seconds) {
                continue;
            }
            if (!slot.handle) {
                sigevent event{};
                event.sigev_notify = SIGEV_THREAD;
                event.sigev_notify_function = callback_;
                event.sigev_value.sival_int = index;
                timer_t handle{};
                if (create_(CLOCK_REALTIME, &event, &handle) != 0) {
                    failed.push_back(index);
                    continue;
                }
                slot.handle = handle;
            }

            itimerspec next{};
            next.it_interval.tv_sec = seconds;
            // A zero period keeps the original single first firing. Zero it_value would disarm it.
            next.it_value = !slot.interval || seconds == 0 ? timespec{20, 1} : timespec{seconds, 0};
            if (set_(*slot.handle, 0, &next, nullptr) != 0) {
                failed.push_back(index);
                continue;
            }
            slot.interval = seconds;
        }
        return failed;
    }

private:
    struct Slot {
        std::optional<timer_t> handle;
        std::optional<int> interval;
    };

    std::array<Slot, 10> slots_{};
    Callback callback_;
    decltype(&timer_create) create_;
    decltype(&timer_settime) set_;
    decltype(&timer_delete) destroy_;
};
