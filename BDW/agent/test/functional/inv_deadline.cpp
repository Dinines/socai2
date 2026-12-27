#include "investigation_deadline.h"

#include <chrono>
#include <future>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>

namespace {
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;

void require(bool condition, const char *label) {
    if (!condition) {
        throw std::runtime_error(label);
    }
}

void expectTimeout(const std::string &source, bdw_inv::Deadline deadline) {
    try {
        bdw_inv::collectUntil(source, deadline);
    } catch (const bdw_inv::CollectionTimeout &) {
        return;
    }
    throw std::runtime_error("timeout accepted a result");
}

void requireReaped() {
    require(waitpid(-1, nullptr, WNOHANG) == -1 && errno == ECHILD,
            "collection left an active or unreaped process");
}

void textSemantics() {
    const auto deadline = Clock::now() + 2s;
    require(bdw_inv::collectUntil("printf 'one\\ntwo\\nlast' | cat", deadline) ==
            "one\ntwo\nlast", "text");
    require(bdw_inv::collectUntil(":", deadline).empty(), "empty text");
    require(bdw_inv::collectUntil("printf 'text'; exit 1", deadline) == "text",
            "nonzero exit with text");
    require(bdw_inv::collectUntil("printf 'a%sb'", deadline) == "ab", "empty placeholder");
    const std::string large(16384, 'x');
    require(bdw_inv::collectUntil("printf '" + large + "'", deadline) == large,
            "multiple reads");
    requireReaped();
}

void repeatedTimeouts() {
    expectTimeout("printf 'late'", Clock::now());
    for (int i = 0; i < 5; ++i) {
        const auto start = Clock::now();
        expectTimeout("printf 'partial'; sleep 1 | cat", start + 60ms);
        require(Clock::now() - start < 700ms, "collection waited for natural completion");
        requireReaped();
        require(bdw_inv::collectUntil("printf 'next'", Clock::now() + 1s) == "next",
                "next collection");
        requireReaped();
    }
}

void changedProcessGroup() {
    const auto start = Clock::now();
    expectTimeout("printf 'partial'; setsid sleep 1 | cat", start + 100ms);
    require(Clock::now() - start < 700ms, "changed process group delayed cancellation");
    requireReaped();
    require(bdw_inv::collectUntil("printf 'next'", Clock::now() + 1s) == "next",
            "collection after changed process group");
    requireReaped();
}

void ownerExit() {
    // Exercise the bypass of automatic destructors without signalling any service.
    int started[2];
    require(pipe(started) == 0, "test pipe");
    const pid_t owner = fork();
    require(owner >= 0, "test owner");
    if (owner == 0) {
        close(started[0]);
        bdw_inv::detail::Collection running("sleep 4", Clock::now() + 8s);
        if (write(started[1], "s", 1) != 1) _exit(1);
        pause();
        _exit(1);
    }
    close(started[1]);
    char marker;
    const bool ready = read(started[0], &marker, 1) == 1 && marker == 's';
    close(started[0]);
    std::this_thread::sleep_for(60ms);
    require(kill(owner, SIGTERM) == 0, "stop test owner");
    int status = 0;
    require(waitpid(owner, &status, 0) == owner && WIFSIGNALED(status) && ready, "owner stopped");
    // This test is a subreaper. The former supervisor must exit, even without
    // a cancellation event from its now absent owner.
    const auto end = Clock::now() + 1200ms;
    while (Clock::now() < end) {
        if (waitpid(-1, nullptr, WNOHANG) < 0 && errno == ECHILD) return;
        std::this_thread::sleep_for(5ms);
    }
    throw std::runtime_error("collection outlived stopped owner");
}

void independentCollections() {
    const auto start = Clock::now();
    std::promise<void> starting;
    auto slow = std::async(std::launch::async, [&] {
        starting.set_value();
        expectTimeout("printf 'partial'; sleep 1 | cat", start + 150ms);
    });
    starting.get_future().wait();
    std::this_thread::sleep_for(20ms);
    auto peer = std::async(std::launch::async, [&] {
        return bdw_inv::collectUntil("sleep 0.8; printf 'peer'", start + 2s);
    });
    require(bdw_inv::collectUntil("printf 'fast'", start + 1s) == "fast", "fast collection");
    require(slow.wait_for(0ms) == std::future_status::timeout, "fast collection blocked");
    slow.get();
    require(peer.wait_for(0ms) == std::future_status::timeout, "cancellation blocked by peer");
    require(peer.get() == "peer", "peer canceled");
    requireReaped();
}
} // namespace

int main() {
    try {
        // The test process adopts any leaked grandchildren so requireReaped can see them.
        require(prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0, "test subreaper");
        textSemantics();
        repeatedTimeouts();
        changedProcessGroup();
        ownerExit();
        independentCollections();
        std::cout << "investigation deadline passed\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
