//
// Created by lychee on 25-3-12.
//

#ifndef BDW_HTTP_THREAD_QUEUE_H
#define BDW_HTTP_THREAD_QUEUE_H

#include <condition_variable>
#include <cstdint>
#include <memory>
#include <mutex>
#include <queue>
#include <string>
#include <utility>

template <typename T>
class threadsafe_queue {
public:
    enum class PushResult { accepted, full, closed };

    struct Counters {
        std::uint64_t accepted = 0;
        std::uint64_t popped = 0;
        std::uint64_t rejected_full = 0;
        std::uint64_t rejected_closed = 0;
    };

    std::string name_;
    std::string name;

    threadsafe_queue(std::string queue_name, int mx = 10240)
        : name_(std::move(queue_name)), max_size_(mx) {}

    threadsafe_queue(const threadsafe_queue &) = delete;
    threadsafe_queue &operator=(const threadsafe_queue &) = delete;

    PushResult push_with_result(T value) {
        auto item = std::make_shared<T>(std::move(value));
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (closed_) {
                ++counters_.rejected_closed;
                return PushResult::closed;
            }
            if (static_cast<int>(items_.size()) >= max_size_) {
                ++counters_.rejected_full;
                return PushResult::full;
            }
            items_.push(std::move(item));
            ++counters_.accepted;
        }
        ready_.notify_one();
        return PushResult::accepted;
    }

    bool push(T value) {
        return push_with_result(std::move(value)) == PushResult::accepted;
    }

    bool push_m(T value) {
        return push(std::move(value));
    }

    void close() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            closed_ = true;
        }
        ready_.notify_all();
    }

    // A null result means the queue is closed and all accepted items were taken.
    std::shared_ptr<T> wait_and_pop() {
        std::unique_lock<std::mutex> lock(mutex_);
        ready_.wait(lock, [this] { return closed_ || !items_.empty(); });
        return take_locked();
    }

    bool wait_and_pop(T &value) {
        return assign(value, wait_and_pop());
    }

    bool try_pop(T &value) {
        std::shared_ptr<T> item;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            item = take_locked();
        }
        return assign(value, std::move(item));
    }

    Counters counters() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return counters_;
    }

    bool empty() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return items_.empty();
    }

    int size() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return static_cast<int>(items_.size());
    }

private:
    std::shared_ptr<T> take_locked() {
        if (items_.empty()) {
            return nullptr;
        }
        auto item = std::move(items_.front());
        items_.pop();
        ++counters_.popped;
        return item;
    }

    static bool assign(T &value, std::shared_ptr<T> item) {
        if (!item) {
            return false;
        }
        value = std::move(*item);
        return true;
    }

    const int max_size_;
    mutable std::mutex mutex_;
    std::condition_variable ready_;
    std::queue<std::shared_ptr<T>> items_;
    Counters counters_;
    bool closed_ = false;
};

#endif // BDW_HTTP_THREAD_QUEUE_H
