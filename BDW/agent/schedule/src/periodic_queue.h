#pragma once

#include <algorithm>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <mutex>
#include <optional>

class PeriodicQueue {
public:
    struct Counters {
        std::uint64_t accepted = 0;
        std::uint64_t popped = 0;
        std::uint64_t merged = 0;
        std::uint64_t rejected_closed = 0;
        std::uint64_t rejected_invalid = 0;
    };

    bool push(int index) {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (closed_) {
                ++counters_.rejected_closed;
                return false;
            }
            if (index < 1 || index > 10) {
                ++counters_.rejected_invalid;
                return false;
            }
            // The FIFO itself tracks pending indices, bounded by the ten timers.
            if (std::find(pending_.begin(), pending_.end(), index) != pending_.end()) {
                ++counters_.merged;
                return false;
            }
            pending_.push_back(index);
            ++counters_.accepted;
        }
        ready_.notify_one();
        return true;
    }

    std::optional<int> wait_and_pop() {
        std::unique_lock<std::mutex> lock(mutex_);
        ready_.wait(lock, [this] { return closed_ || !pending_.empty(); });
        if (pending_.empty()) {
            return std::nullopt;
        }
        const int index = pending_.front();
        pending_.pop_front();
        ++counters_.popped;
        return index;
    }

    void close() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            closed_ = true;
        }
        ready_.notify_all();
    }

    Counters counters() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return counters_;
    }

private:
    mutable std::mutex mutex_;
    std::condition_variable ready_;
    std::deque<int> pending_;
    Counters counters_;
    bool closed_ = false;
};
