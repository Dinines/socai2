#include "httplib.h"

#include <chrono>
#include <iostream>
#include <sys/socket.h>
#include <unistd.h>

namespace {
bool check_wait(int reader, int writer) {
    using Clock = std::chrono::steady_clock;
    httplib::detail::SocketStream expired(reader, 10, 0, 10, 0, 100,
                                          Clock::now() - std::chrono::seconds(1));
    if (expired.wait_readable()) {
        return false;
    }

    const char byte = 'x';
    if (write(writer, &byte, 1) != 1 || expired.wait_readable()) {
        return false;
    }

    httplib::detail::SocketStream within_limit(reader, 10, 0, 10, 0, 10000, Clock::now());
    httplib::detail::SocketStream without_limit(reader, 10, 0, 10, 0);
    return within_limit.wait_readable() && without_limit.wait_readable();
}
} // namespace

int main() {
    int sockets[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, sockets) != 0) {
        return 1;
    }
    const bool passed = check_wait(sockets[0], sockets[1]);
    close(sockets[0]);
    close(sockets[1]);
    if (!passed) {
        return 2;
    }
    std::cout << "PASS http_wait\n";
    return 0;
}
