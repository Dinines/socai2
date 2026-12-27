#include "periodic_reports.h"

#include <chrono>
#include <future>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>

namespace {
using namespace std::chrono_literals;

bool drain_with_update() {
    const ScheduleSettings initial{{"first"}, {"network-a"}, "tasks-a", "modules-a"};
    const ScheduleSettings updated{{"second"}, {}, "tasks-b", "modules-b"};
    std::promise<void> started, release;
    auto entered = started.get_future();
    auto gate = release.get_future();
    const auto caller = std::this_thread::get_id();
    std::thread::id worker;
    std::vector<int> order;
    bool valid = true;
    PublishedSettings current(initial);
    const auto old = current.snapshot();
    PeriodicReports reports(current, [&](int index, const ScheduleSettings &settings) {
        if (order.empty()) {
            worker = std::this_thread::get_id();
            started.set_value();
            gate.wait();
        }
        const auto &expected = order.empty() ? initial : updated;
        valid = valid && worker != caller && std::this_thread::get_id() == worker &&
                settings.file_check_list == expected.file_check_list &&
                settings.if_name == expected.if_name && settings.rc_d == expected.rc_d &&
                settings.sys_module == expected.sys_module;
        order.push_back(index);
        if (index == 8) {
            throw std::runtime_error("simulated report failure");
        }
    });

    bool accepted = reports.request(3) && entered.wait_for(2s) == std::future_status::ready;
    for (int index : {0, 1, 2, 9, 10, 11}) {
        accepted = accepted && !reports.request(index);
    }
    // The active 3 may be queued once more, behind the other pending reports.
    for (int index : {8, 6, 3, 4, 5, 7}) {
        accepted = accepted && reports.request(index) && !reports.request(index);
    }
    current.publish(updated);
    accepted = accepted && old->sys_module == initial.sys_module &&
               current.snapshot()->sys_module == updated.sys_module;
    reports.close();
    accepted = accepted && !reports.request(3);
    release.set_value();
    reports.join();
    reports.join();
    return accepted && valid && order == std::vector<int>{3, 8, 6, 3, 4, 5, 7};
}
} // namespace

int main() {
    if (!drain_with_update()) {
        return 1;
    }
    PublishedSettings current({});
    PeriodicReports idle(current, [](int, const ScheduleSettings &) {});
    idle.join();
    if (idle.request(3)) {
        return 2;
    }
    std::cout << "PASS periodic_reports\n";
    return 0;
}
