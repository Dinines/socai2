#pragma once

#include "../../client/src/client_shutdown.h"
#include "periodic_queue.h"
#include "schedule_callback_gate.h"
#include "stop_wait.h"

#include <thread>

// Outlives the dispatch loop but must be destroyed before the workers and stop descriptor.
class ScheduleStopWaiter {
public:
    template<class Investigations, class Reports>
    ScheduleStopWaiter(bdw_runtime::StopNotification &stop, PeriodicQueue &queue,
                       Investigations &investigations, Reports &reports)
        : stop_(stop), waiter_([&stop, &queue, &investigations, &reports] {
            bdw_runtime::wait_for_stop(stop.fd(), -1);
            investigations.close();
            reports.close();
            queue.close();
            scheduleCallbackGate().close();
        }) {}

    ~ScheduleStopWaiter() { join(); }

    void join() {
        if (!waiter_.joinable()) return;
        // Also release the waiter if the dispatch loop unwinds without a signal.
        stop_.request();
        waiter_.join();
    }

private:
    bdw_runtime::StopNotification &stop_;
    std::thread waiter_;
};
