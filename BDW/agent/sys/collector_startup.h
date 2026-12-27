#pragma once

#include "maintenance_control.h"
#include <atomic>
#include <memory>
#include <stdexcept>
#include <sys/eventfd.h>

namespace bdw_runtime {
// Owned by a single collection cycle, until after every producer has joined.
// Each enabled producer signals exactly once, including on early return.
class CollectorStartup {
    int fd_;
    std::size_t pending_ = 0;
    std::atomic<bool> failed_{false};

    void complete(bool ok) {
        if (!ok) failed_.store(true);
        while (::eventfd_write(fd_, 1) < 0 && errno == EINTR) {}
    }

public:
    CollectorStartup() : fd_(::eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK)) {
        if (fd_ < 0) throw std::runtime_error("Cannot create startup notification");
    }
    ~CollectorStartup() { if (fd_ >= 0) ::close(fd_); }
    class Check {
        CollectorStartup *owner_;
    public:
        explicit Check(CollectorStartup &owner) : owner_(&owner) { ++owner.pending_; }
        Check(const Check&) = delete;
        Check& operator=(const Check&) = delete;
        ~Check() { if (owner_) owner_->complete(false); }
        void initialized() {
            owner_->complete(true);
            owner_ = nullptr;
        }
    };

    static std::unique_ptr<Check> require(CollectorStartup *owner) {
        return owner ? std::make_unique<Check>(*owner) : nullptr;
    }

    bool wait(const MaintenanceControl &control, int stop_fd, bool &stopped) {
        while (pending_ && !failed_.load()) {
            const auto event = control.wait(stop_fd, -1, fd_);
            if (event == ControlEvent::Stop) stopped = true;
            if (event != ControlEvent::Activity) return false;
            eventfd_t count;
            if (::eventfd_read(fd_, &count) < 0) {
                if (errno == EINTR) continue;
                return false;
            }
            if (count > pending_) return false;
            pending_ -= count;
        }
        return !failed_.load();
    }
};
} // namespace bdw_runtime
