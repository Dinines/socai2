#pragma once

#include "../../sys/maintenance_control.h"
#include "investigation_workers.h"
#include "periodic_reports.h"
#include "stop_wait.h"

#include "../../client/src/client_shutdown.h"
#include <sys/eventfd.h>
#include <thread>

namespace bdw_runtime {
// This fd lives longer than both worker pools. A wakeup is a hint to recheck
// both predicates, never an acknowledgement by itself.
class ScheduleMaintenance {
    int idle_ = -1;
    StopNotification &stop_;
    std::thread listener_;

public:
    explicit ScheduleMaintenance(StopNotification &stop) : stop_(stop) {}
    ~ScheduleMaintenance() {
        join();
        if (idle_ >= 0) ::close(idle_);
    }
    void join() {
        if (listener_.joinable()) {
            stop_.request();
            listener_.join();
        }
    }
    bool start(const MaintenanceControl &control, bdw_inv::InvestigationWorkers &inv,
               PeriodicReports &reports) {
        if (!control.enabled()) return true;
        idle_ = ::eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
        if (idle_ < 0) return false;
        if (control.start_paused()) {
            inv.pause(idle_);
            reports.pause(idle_);
        }
        if (!control.ready("bdw_sch")) return false;
        listener_ = std::thread([this, &control, &inv, &reports] {
            bool draining = false;
            while (!wait_for_stop(stop_.fd(), 0)) {
                if (draining && inv.drained() && reports.drained()) {
                    if (!control.send("DRAINED")) break;
                    draining = false;
                }
                const auto event = control.wait(stop_.fd(), -1, idle_);
                if (event == ControlEvent::Pause) {
                    inv.pause(idle_);
                    reports.pause(idle_);
                    if (!control.send("PAUSED")) break;
                    draining = true;
                } else if (event == ControlEvent::Resume) {
                    draining = false;
                    reports.resume();
                    inv.resume();
                    if (!control.ready("bdw_sch")) break;
                } else if (event == ControlEvent::Activity) {
                    eventfd_t count;
                    if (::eventfd_read(idle_, &count) < 0 && errno != EINTR) break;
                } else {
                    break;
                }
            }
            stop_.request();
        });
        return true;
    }
};
} // namespace bdw_runtime
