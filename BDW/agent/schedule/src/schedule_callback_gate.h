#pragma once

#include <condition_variable>
#include <cstddef>
#include <mutex>

class ScheduleCallbackGate {
public:
    class Token {
    public:
        Token(const Token &) = delete;
        Token &operator=(const Token &) = delete;

        explicit operator bool() const {
            return gate_ != nullptr;
        }

        ~Token() {
            if (gate_) {
                gate_->leave();
            }
        }

    private:
        friend class ScheduleCallbackGate;
        explicit Token(ScheduleCallbackGate *gate) : gate_(gate) {}

        ScheduleCallbackGate *gate_;
    };

    [[nodiscard]] Token tryEnter() {
        std::lock_guard<std::mutex> lock(mutex_);
        if (closed_) {
            return Token(nullptr);
        }
        ++active_;
        return Token(this);
    }

    void close() {
        std::unique_lock<std::mutex> lock(mutex_);
        closed_ = true;
        drained_.wait(lock, [this] { return active_ == 0; });
    }

private:
    void leave() {
        std::lock_guard<std::mutex> lock(mutex_);
        if (--active_ == 0) {
            drained_.notify_all();
        }
    }

    std::mutex mutex_;
    std::condition_variable drained_;
    std::size_t active_ = 0;
    bool closed_ = false;
};

inline ScheduleCallbackGate &scheduleCallbackGate() {
    // SIGEV_THREAD can start after timer_delete, even during static destruction.
    static auto *const gate = new ScheduleCallbackGate;
    return *gate;
}
