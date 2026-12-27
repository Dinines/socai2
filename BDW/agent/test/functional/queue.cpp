#include "thread_queue.h"

#include <array>
#include <atomic>
#include <chrono>
#include <future>
#include <thread>
#include <type_traits>
#include <vector>

namespace {
using Queue = threadsafe_queue<int>;
static_assert(!std::is_copy_constructible_v<Queue>);

bool fifo_and_capacity() {
    Queue queue("fifo", 2);
    int value = -1;
    if (queue.try_pop(value) || !queue.push(1) || !queue.push_m(2) ||
        queue.push(3) || queue.push_m(4) || queue.size() != 2) {
        return false;
    }
    if (!queue.try_pop(value) || value != 1 || !queue.push(5)) {
        return false;
    }
    queue.close();
    queue.close();
    if (queue.push(6) || queue.push_m(7) || !queue.wait_and_pop(value) || value != 2) {
        return false;
    }
    const auto last = queue.wait_and_pop();
    if (!last || *last != 5 || queue.wait_and_pop() || queue.wait_and_pop(value) ||
        queue.try_pop(value) || value != 2 || !queue.empty()) {
        return false;
    }
    const auto counts = queue.counters();
    return counts.accepted == 3 && counts.popped == 3 &&
           counts.rejected_full == 2 && counts.rejected_closed == 2;
}

bool wake_waiters() {
    Queue queue("waiters");
    std::atomic<int> started{0};
    std::array<std::future<bool>, 4> waiters;
    for (auto &waiter : waiters) {
        waiter = std::async(std::launch::async, [&] {
            ++started;
            return !queue.wait_and_pop();
        });
    }
    while (started.load() != static_cast<int>(waiters.size())) {
        std::this_thread::yield();
    }
    const bool blocked = waiters.front().wait_for(std::chrono::milliseconds(20)) ==
                         std::future_status::timeout;
    queue.close();
    for (auto &waiter : waiters) {
        if (!waiter.get()) {
            return false;
        }
    }
    return blocked && queue.counters().popped == 0;
}

bool concurrent_delivery(bool close_early) {
    constexpr int producers = 4;
    constexpr int per_producer = 1000;
    constexpr int total = producers * per_producer;
    Queue queue("concurrent", close_early ? 64 : total);
    std::array<bool, total> accepted{};
    std::array<bool, total> seen{};
    std::array<int, producers> last{};
    last.fill(-1);
    std::promise<void> start;
    auto gate = start.get_future().share();
    std::atomic<int> started{0};
    std::vector<std::thread> writers;
    for (int producer = 0; producer < producers; ++producer) {
        writers.emplace_back([&, producer] {
            gate.wait();
            for (int index = 0; index < per_producer; ++index) {
                const int id = producer * per_producer + index;
                accepted[id] = queue.push(id);
                if (index == 0) {
                    ++started;
                }
            }
        });
    }
    auto consumer = std::async(std::launch::async, [&] {
        while (auto item = queue.wait_and_pop()) {
            const int id = *item;
            if (id < 0 || id >= total || seen[id] || id <= last[id / per_producer]) {
                return false;
            }
            seen[id] = true;
            last[id / per_producer] = id;
        }
        return true;
    });
    start.set_value();
    if (close_early) {
        while (started.load() != producers) {
            std::this_thread::yield();
        }
        queue.close();
    }
    for (auto &writer : writers) {
        writer.join();
    }
    queue.close();
    if (!consumer.get() || accepted != seen || !queue.empty() || queue.push(total)) {
        return false;
    }
    std::uint64_t delivered = 0;
    for (bool item : seen) {
        delivered += item;
    }
    const auto counts = queue.counters();
    return delivered > 0 && (close_early || delivered == total) &&
           counts.accepted == delivered && counts.popped == delivered &&
           counts.rejected_closed >= 1 &&
           counts.accepted + counts.rejected_full + counts.rejected_closed == total + 1;
}
} // namespace

int main() {
    if (!fifo_and_capacity()) {
        return 1;
    }
    if (!wake_waiters()) {
        return 2;
    }
    if (!concurrent_delivery(false)) {
        return 3;
    }
    if (!concurrent_delivery(true)) {
        return 4;
    }
    return 0;
}
