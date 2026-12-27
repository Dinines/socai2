#pragma once
#include "../config/client_version.h"

#include <cerrno>
#include <charconv>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <string>
#include <string_view>
#include <sys/socket.h>
#include <unistd.h>

namespace bdw_runtime {
enum class ControlEvent { Stop, Pause, Resume, Disconnected, Timeout, Activity };

// One inherited socket per foreground child. No path to discover, reuse or unlink.
class MaintenanceControl {
    int fd_ = -1;
    bool valid_ = false;
    bool start_paused_ = false;

public:
    MaintenanceControl() {
        const char *mode = std::getenv("BDW_START_PAUSED");
        if (mode && std::strcmp(mode, "0") && std::strcmp(mode, "1")) return;
        start_paused_ = mode && *mode == '1';
        const char *value = std::getenv("BDW_CONTROL_FD");
        if (!value) {
            valid_ = !start_paused_;
            return;
        }
        int fd = -1;
        const char *end = value + std::strlen(value);
        const auto parsed = std::from_chars(value, end, fd);
        if (parsed.ec != std::errc{} || parsed.ptr != end || fd < 3) return;
        int type = 0;
        socklen_t len = sizeof type;
        sockaddr_storage peer{};
        socklen_t peer_len = sizeof peer;
        if (::getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &len) || type != SOCK_SEQPACKET ||
            ::getpeername(fd, reinterpret_cast<sockaddr *>(&peer), &peer_len) ||
            peer.ss_family != AF_UNIX || ::fcntl(fd, F_SETFD, FD_CLOEXEC) ||
            ::unsetenv("BDW_CONTROL_FD") || ::unsetenv("BDW_START_PAUSED")) return;
        fd_ = fd;
        valid_ = true;
    }

    MaintenanceControl(const MaintenanceControl&) = delete;
    MaintenanceControl& operator=(const MaintenanceControl&) = delete;
    ~MaintenanceControl() { if (enabled()) ::close(fd_); }
    bool valid() const { return valid_; }
    bool enabled() const { return fd_ >= 0; }
    bool start_paused() const { return start_paused_; }

    bool send(const char *message) const {
        if (!enabled()) return valid_;
        const auto size = std::strlen(message);
        ssize_t n;
        do {
            n = ::send(fd_, message, size, MSG_NOSIGNAL | MSG_DONTWAIT);
        } while (n < 0 && errno == EINTR);
        return n == static_cast<ssize_t>(size);
    }

    bool ready(const char *component) const {
        return send((std::string("READY ") + component + " " + CLIENT_VERSION).c_str());
    }

    ControlEvent wait(int stop_fd, int timeout_ms = -1, int activity_fd = -1) const {
        pollfd fds[]{{stop_fd, POLLIN, 0}, {fd_, POLLIN, 0}, {activity_fd, POLLIN, 0}};
        for (;;) {
            const int n = ::poll(fds, 3, timeout_ms);
            if (n < 0 && errno == EINTR) continue;
            if (fds[0].revents) return ControlEvent::Stop;
            if (n == 0) return ControlEvent::Timeout;
            if (n < 0 || (fds[1].revents & (POLLERR | POLLNVAL)))
                return ControlEvent::Disconnected;
            if (fds[1].revents & POLLIN) {
                char buf[8];
                const auto count = ::recv(fd_, buf, sizeof buf, MSG_DONTWAIT | MSG_TRUNC);
                if (count < 0 && errno == EINTR) continue;
                if (count == 4 && std::string_view(buf, 4) == "STOP") return ControlEvent::Stop;
                if (count == 5 && std::string_view(buf, 5) == "PAUSE") return ControlEvent::Pause;
                if (count == 6 && std::string_view(buf, 6) == "RESUME") return ControlEvent::Resume;
                return ControlEvent::Disconnected;
            }
            if (fds[1].revents & POLLHUP) return ControlEvent::Disconnected;
            if (fds[2].revents) return ControlEvent::Activity;
        }
    }
};
} // namespace bdw_runtime
