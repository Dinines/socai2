#pragma once

#include "periodic_queue.h"
#include "schedule_settings.h"
#include "pool.h"

#include <cstdio>
#include <cerrno>
#include <sys/eventfd.h>
#include <functional>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <utility>

class PeriodicReports {
public:
    using Run = std::function<void(int, const ScheduleSettings &)>;

    PeriodicReports(const PublishedSettings &settings, Run run)
        : run_(std::move(run)), settings_(settings) {
        if (!run_) {
            throw std::invalid_argument("Missing periodic report callback");
        }
        pool_ = std::make_unique<lc::ThreadPool>(1);
        // The bounded queue owns all pending indices. Submit only the consumer loop.
        pool_->enqueue([this] { work(); });
    }

    ~PeriodicReports() { join(); }

    bool request(int index) {
        std::lock_guard<std::mutex> lock(mutex_);
        if (idle_fd_ >= 0 || index < 3 || index > 8 || !queue_.push(index)) return false;
        ++outstanding_;
        return true;
    }

    void pause(int idle_fd) {
        std::lock_guard<std::mutex> lock(mutex_);
        idle_fd_ = idle_fd;
    }

    void resume() {
        std::lock_guard<std::mutex> lock(mutex_);
        idle_fd_ = -1;
    }

    bool drained() {
        std::lock_guard<std::mutex> lock(mutex_);
        return idle_fd_ >= 0 && outstanding_ == 0;
    }

    void close() { queue_.close(); }

    void join() {
        close();
        std::call_once(joined_, [this] { pool_.reset(); });
    }

private:
    void work() {
        while (const auto index = queue_.wait_and_pop()) {
            // Take the latest snapshot at dispatch and retain it throughout this report.
            const auto settings = settings_.snapshot();
            try {
                run_(*index, *settings);
            } catch (...) {
                std::fprintf(stderr, "periodic report %d failed\n", *index);
            }
            // A pop alone does not mean that the HTTP callback has returned.
            std::lock_guard<std::mutex> lock(mutex_);
            if (--outstanding_ == 0 && idle_fd_ >= 0) {
                while (::eventfd_write(idle_fd_, 1) < 0 && errno == EINTR) {}
            }
        }
    }

    std::mutex mutex_;
    std::size_t outstanding_ = 0;
    int idle_fd_ = -1;
    const Run run_;
    PeriodicQueue queue_;
    const PublishedSettings &settings_;
    std::once_flag joined_;
    std::unique_ptr<lc::ThreadPool> pool_;
};
