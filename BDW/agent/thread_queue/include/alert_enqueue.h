#ifndef BDW_HTTP_ALERT_ENQUEUE_H
#define BDW_HTTP_ALERT_ENQUEUE_H

#include <atomic>
#include <cstdint>
#include <string>
#include <utility>

#include "http_stru.h"
#include "spdlog/logger.h"
#include "thread_queue.h"

namespace bdw_queue {

class AlertEnqueuer {
public:
    explicit AlertEnqueuer(const char *source) : source_(source) {}

    bool submit(threadsafe_queue<bdw_http::AlertReport> &queue,
                bdw_http::AlertReport value, spdlog::logger &logger) {
        using PushResult = threadsafe_queue<bdw_http::AlertReport>::PushResult;
        const auto result = queue.push_with_result(std::move(value));
        if (result == PushResult::accepted) {
            return true;
        }

        const bool full = result == PushResult::full;
        auto &counter = full ? rejected_full_ : rejected_closed_;
        const auto count = counter.fetch_add(1, std::memory_order_relaxed) + 1;
        if (count != 0 && (count & (count - 1)) == 0) {
            logger.warn("alert enqueue rejected source={} reason={} count={}",
                        source_, full ? "full" : "closed", count);
        }
        return false;
    }

    std::uint64_t rejected_full() const {
        return rejected_full_.load(std::memory_order_relaxed);
    }

    std::uint64_t rejected_closed() const {
        return rejected_closed_.load(std::memory_order_relaxed);
    }

private:
    const std::string source_;
    std::atomic<std::uint64_t> rejected_full_{0};
    std::atomic<std::uint64_t> rejected_closed_{0};
};

} // namespace bdw_queue

#endif // BDW_HTTP_ALERT_ENQUEUE_H
