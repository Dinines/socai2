#pragma once

#include "http_stru.h"
#include "pool.h"

#include <condition_variable>
#include <cerrno>
#include <sys/eventfd.h>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <utility>

namespace bdw_inv {

class InvestigationWorkers {
public:
    using Fetch = std::function<bdw_http::ClientInvCommandResp(std::size_t)>;
    using Run = std::function<void(std::size_t, const std::string &, const bdw_http::InvCommand &)>;

    InvestigationWorkers(std::size_t count, Fetch fetch, Run run)
        : fetch_(std::move(fetch)), run_(std::move(run)) {
        if (count == 0 || !fetch_ || !run_) {
            throw std::invalid_argument("Invalid investigation workers");
        }
        pool_ = std::make_unique<lc::ThreadPool>(count);
        try {
            // Submit one long-lived loop per slot. Individual tasks stay in the bounded batch.
            for (std::size_t index = 0; index < count; ++index) {
                pool_->enqueue([this, index] { work(index); });
            }
        } catch (...) {
            join();
            throw;
        }
    }

    ~InvestigationWorkers() { join(); }

    bool request() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (closed_ || idle_fd_ >= 0 || requested_) {
                return false;
            }
            requested_ = true;
        }
        ready_.notify_one();
        return true;
    }

    // A queued trigger has not claimed anything. A fetch in progress, on
    // the other hand, retains its whole response, including serial items.
    void pause(int idle_fd) {
        std::lock_guard<std::mutex> lock(mutex_);
        idle_fd_ = idle_fd;
        requested_ = false;
    }

    void resume() {
        std::lock_guard<std::mutex> lock(mutex_);
        idle_fd_ = -1;
    }

    bool drained() {
        std::lock_guard<std::mutex> lock(mutex_);
        return idle_fd_ >= 0 && !fetching_ && !pending_ && active_ == 0;
    }

    void close() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            closed_ = true;
            requested_ = false;
        }
        ready_.notify_all();
    }

    // The owner joins outside the callbacks. An in-flight fetch still drains its batch.
    void join() {
        close();
        std::call_once(joined_, [this] { pool_.reset(); });
    }

private:
    using Batch = bdw_http::ClientInvCommandResp;
    static constexpr std::size_t maxBatchSize = 50;

    static bool ordinary(const bdw_http::InvCommand &task) {
        using Category = bdw_http::InvestigationCategory;
        return task.category >= Category::NetLS && task.category <= Category::CheckBashrc;
    }

    bool readyToWork() const {
        if (fetching_ || exclusive_) {
            return false;
        }
        if (pending_) {
            return active_ == 0 || ordinary(pending_->category[next_]);
        }
        return closed_ || requested_;
    }

    std::shared_ptr<const Batch> fetchBatch(std::size_t index) {
        try {
            auto batch = fetch_(index);
            if (batch.category.size() > maxBatchSize) {
                std::fputs("investigation batch exceeds limit\n", stderr);
            } else if (!batch.category.empty()) {
                return std::make_shared<Batch>(std::move(batch));
            }
        } catch (...) {
            std::fputs("investigation fetch failed\n", stderr);
        }
        return {};
    }

    void notifyIdle() {
        if (idle_fd_ >= 0 && !fetching_ && !pending_ && active_ == 0) {
            while (::eventfd_write(idle_fd_, 1) < 0 && errno == EINTR) {}
        }
    }

    void work(std::size_t index) {
        std::unique_lock<std::mutex> lock(mutex_);
        for (;;) {
            ready_.wait(lock, [this] { return readyToWork(); });
            if (!pending_) {
                if (closed_) {
                    return;
                }
                requested_ = false;
                fetching_ = true;
                lock.unlock();
                auto batch = fetchBatch(index);
                lock.lock();
                pending_ = std::move(batch);
                next_ = 0;
                fetching_ = false;
                notifyIdle();
                ready_.notify_all();
                continue;
            }

            // Each worker retains the identity and task even after the next fetch.
            const auto batch = pending_;
            const auto &task = batch->category[next_++];
            if (next_ == batch->category.size()) {
                pending_.reset();
            }
            ++active_;
            exclusive_ = !ordinary(task);
            lock.unlock();
            try {
                run_(index, batch->agent_guid, task);
            } catch (...) {
                std::fputs("investigation run failed\n", stderr);
            }
            lock.lock();
            --active_;
            exclusive_ = false;
            notifyIdle();
            ready_.notify_all();
        }
    }

    const Fetch fetch_;
    const Run run_;
    std::once_flag joined_;
    std::mutex mutex_;
    std::condition_variable ready_;
    std::shared_ptr<const Batch> pending_;
    std::size_t next_ = 0;
    std::size_t active_ = 0;
    int idle_fd_ = -1;
    bool requested_ = false;
    bool fetching_ = false;
    bool exclusive_ = false;
    bool closed_ = false;
    std::unique_ptr<lc::ThreadPool> pool_;
};

} // namespace bdw_inv
