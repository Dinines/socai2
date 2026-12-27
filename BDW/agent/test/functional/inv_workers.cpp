#include "investigation_workers.h"

#include <atomic>
#include <chrono>
#include <future>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using namespace std::chrono_literals;
using bdw_inv::InvestigationWorkers;
using Batch = bdw_http::ClientInvCommandResp;
using Category = bdw_http::InvestigationCategory;
using Task = bdw_http::InvCommand;

struct Signal {
    std::promise<void> promise;
    std::future<void> event = promise.get_future();

    void send() { promise.set_value(); }
    bool wait() { return event.wait_for(2s) == std::future_status::ready; }
    bool blocked() { return event.wait_for(30ms) == std::future_status::timeout; }
};

Task item(std::string id, Category category = Category::NetLS) {
    return {category, std::move(id), {}, {}};
}

bool parallel_batches() {
    Signal started, release, bDone, cDone;
    std::atomic<int> fetches{0};
    std::atomic<bool> valid{true};
    std::size_t workerA = 2;
    std::size_t workerB = 2;
    InvestigationWorkers workers(2, [&](std::size_t index) -> Batch {
        if (index >= 2) {
            valid = false;
        }
        if (++fetches == 1) {
            return {"first", {}, {}, {item("A"), item("B")}};
        }
        return {"second", {}, {}, {item("C")}};
    }, [&](std::size_t index, const std::string &agent, const Task &task) {
        if (task.inv_uuid == "A") {
            workerA = index;
            started.send();
            if (!release.wait() || agent != "first" || task.inv_uuid != "A") {
                valid = false;
            }
        } else if (task.inv_uuid == "B") {
            workerB = index;
            if (agent != "first") {
                valid = false;
            }
            bDone.send();
        } else if (task.inv_uuid == "C") {
            if (agent != "second") {
                valid = false;
            }
            cDone.send();
        } else {
            valid = false;
        }
    });

    const bool completed = workers.request() && started.wait() && bDone.wait() &&
                           workers.request() && cDone.wait();
    release.send();
    workers.join();
    return completed && valid && fetches == 2 && workerA < 2 && workerB < 2 &&
           workerA != workerB;
}

bool single_fetch_and_merge() {
    Signal entered, release, done;
    std::atomic<int> fetches{0};
    std::atomic<int> inFlight{0};
    std::atomic<bool> valid{true};
    InvestigationWorkers workers(2, [&](std::size_t) -> Batch {
        if (++inFlight != 1) {
            valid = false;
        }
        const int call = ++fetches;
        if (call == 1) {
            entered.send();
            if (!release.wait()) {
                valid = false;
            }
        }
        --inFlight;
        if (call == 1) {
            return {};
        }
        return {"agent", {}, {}, {item("next")}};
    }, [&](std::size_t, const std::string &, const Task &) { done.send(); });

    const bool accepted = workers.request() && entered.wait() && workers.request() &&
                          !workers.request() && !workers.request() && done.blocked() &&
                          fetches == 1;
    release.send();
    const bool completed = done.wait();
    workers.join();
    return accepted && completed && valid && fetches == 2;
}

bool serial_boundary_and_close() {
    Signal before, releaseBefore, boundary, releaseBoundary, after;
    std::atomic<int> fetches{0};
    std::atomic<bool> valid{true};
    InvestigationWorkers workers(3, [&](std::size_t) -> Batch {
        ++fetches;
        return {"agent", {}, {}, {item("before"), item("barrier", Category::UnknownC),
                                   item("after", Category::CheckBashrc)}};
    }, [&](std::size_t, const std::string &, const Task &task) {
        if (task.inv_uuid == "before") {
            before.send();
            if (!releaseBefore.wait()) {
                valid = false;
            }
        } else if (task.inv_uuid == "barrier") {
            boundary.send();
            if (!releaseBoundary.wait()) {
                valid = false;
            }
        } else {
            after.send();
        }
    });

    const bool queued = workers.request() && before.wait() && workers.request();
    workers.close();
    const bool waited = !workers.request() && boundary.blocked();
    releaseBefore.send();
    const bool exclusive = boundary.wait() && after.blocked();
    releaseBoundary.send();
    workers.join();
    return queued && waited && exclusive && after.wait() && valid && fetches == 1;
}

bool close_during_fetch() {
    Signal entered, release;
    std::atomic<int> fetches{0};
    std::atomic<int> completed{0};
    bool valid = true;
    {
        InvestigationWorkers workers(2, [&](std::size_t) -> Batch {
            ++fetches;
            entered.send();
            valid = release.wait();
            return {"agent", {}, {}, {item("A"), item("B")}};
        }, [&](std::size_t, const std::string &, const Task &) { ++completed; });
        const bool queued = workers.request() && entered.wait() && workers.request();
        workers.close();
        const bool rejected = !workers.request();
        release.send();
        if (!queued || !rejected) {
            return false;
        }
    }
    return valid && fetches == 1 && completed == 2;
}

bool failures_and_limits() {
    Signal done;
    std::atomic<int> fetches{0};
    std::vector<std::string> ran;
    bool valid = true;
    InvestigationWorkers workers(1, [&](std::size_t) -> Batch {
        const int call = ++fetches;
        if (call < 4 && !workers.request()) {
            valid = false;
        }
        if (call == 1) {
            throw std::runtime_error("synthetic fetch failure");
        }
        if (call == 2) {
            return {"agent", {}, {}, std::vector<Task>(51, item("oversized"))};
        }
        if (call == 3) {
            Batch batch;
            batch.category.push_back(item("barrier", Category::UnknownC));
            for (int i = 1; i < 50; ++i) {
                batch.category.push_back(item(std::to_string(i)));
            }
            return batch;
        }
        return {"agent", {}, {}, {item("next")}};
    }, [&](std::size_t, const std::string &, const Task &task) {
        ran.push_back(task.inv_uuid);
        if (task.inv_uuid == "barrier" || task.inv_uuid == "1") {
            throw std::runtime_error("synthetic run failure");
        }
        if (task.inv_uuid == "next") {
            done.send();
        }
    });

    const bool completed = workers.request() && done.wait();
    workers.join();
    if (!completed || !valid || fetches != 4 || ran.size() != 51 ||
        ran.front() != "barrier" || ran.back() != "next") {
        return false;
    }
    for (int i = 1; i < 50; ++i) {
        if (ran[i] != std::to_string(i)) {
            return false;
        }
    }
    return true;
}
} // namespace

int main() {
    const struct {
        const char *name;
        bool (*test)();
    } cases[] = {
        {"parallel_batches", parallel_batches},
        {"single_fetch_and_merge", single_fetch_and_merge},
        {"serial_boundary_and_close", serial_boundary_and_close},
        {"close_during_fetch", close_during_fetch},
        {"failures_and_limits", failures_and_limits},
    };
    for (const auto &test : cases) {
        if (!test.test()) {
            std::cerr << "FAIL " << test.name << '\n';
            return 1;
        }
        std::cout << "PASS " << test.name << '\n';
    }
    return 0;
}
