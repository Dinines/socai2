#pragma once

#include <array>
#include <cctype>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <fcntl.h>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>
#include <sys/stat.h>
#include <unistd.h>

namespace bdw_heartbeat {

struct Host {
    long hz = 0, pageBytes = 0;
    std::int64_t bootSeconds = 0, totalKiB = 0;
    double uptime = 0;
};

struct Sample {
    pid_t pid;
    std::string comm, state, startAt;
    std::int64_t rssKiB, cpuPercent;
    std::string detail;
};

inline Host readHost() {
    Host host;
    host.hz = ::sysconf(_SC_CLK_TCK);
    host.pageBytes = ::sysconf(_SC_PAGESIZE);
    std::ifstream stat("/proc/stat");
    std::string line;
    while (std::getline(stat, line)) {
        if (line.compare(0, 6, "btime ") == 0) {
            std::istringstream(line.substr(6)) >> host.bootSeconds;
            break;
        }
    }
    std::ifstream mem("/proc/meminfo");
    std::string key;
    if (mem >> key && key == "MemTotal:") mem >> host.totalKiB;
    std::ifstream up("/proc/uptime");
    up.imbue(std::locale::classic());
    up >> host.uptime;
    return host;
}

inline std::string effectiveUid(std::istream& status) {
    std::string line;
    while (std::getline(status, line)) {
        if (line.compare(0, 4, "Uid:") != 0) continue;
        unsigned long real, effective;
        if (std::istringstream(line.substr(4)) >> real >> effective)
            return std::to_string(effective);
        break;
    }
    return "unknown";
}

inline std::string percent(long double part, long double total) {
    if (!(total > 0) || !std::isfinite(total)) return "unknown";
    std::ostringstream s;
    s.imbue(std::locale::classic());
    s << std::fixed << std::setprecision(3) << 100 * part / total;
    return s.str();
}

// stat fields 3..24 follow the final ')' of comm. Do not parse comm by spaces.
inline std::optional<Sample> parse(const std::string& line, pid_t expected,
                                   std::string_view role, const Host& host,
                                   const std::string& euid) {
    const auto prefix = std::to_string(expected) + " (";
    const auto end = line.rfind(')');
    if (expected <= 0 || line.compare(0, prefix.size(), prefix) != 0 ||
        end == std::string::npos || end <= prefix.size() ||
        std::string_view(line).substr(prefix.size(), end - prefix.size()) != role ||
        host.hz <= 0 || host.pageBytes < 1024 || host.pageBytes % 1024 != 0)
        return std::nullopt;

    std::istringstream in(line.substr(end + 1));
    std::array<std::string, 25> field;
    for (unsigned i = 3; i <= 24; ++i) if (!(in >> field[i])) return std::nullopt;
    if (field[3].size() != 1 || !std::isalpha(static_cast<unsigned char>(field[3][0])))
        return std::nullopt;
    const auto number = [&](int index, std::int64_t& value) {
        const auto& s = field[index];
        const auto stop = s.data() + s.size();
        const auto r = std::from_chars(s.data(), stop, value);
        return r.ec == std::errc() && r.ptr == stop && value >= 0;
    };
    std::int64_t ppid, userTicks, kernelTicks, startTicks, virtualBytes, pages;
    if (!number(4, ppid) || !number(14, userTicks) || !number(15, kernelTicks) ||
        !number(22, startTicks) || !number(23, virtualBytes) || !number(24, pages) ||
        pages > std::numeric_limits<std::int64_t>::max() / (host.pageBytes / 1024))
        return std::nullopt;
    const auto rss = pages * (host.pageBytes / 1024);
    // Keep the existing local-time string. If unavailable, never invent a start.
    std::string start;
    if (host.bootSeconds > 0 &&
        startTicks / host.hz <= std::numeric_limits<std::time_t>::max() - host.bootSeconds) {
        const std::time_t t = host.bootSeconds + startTicks / host.hz;
        std::tm local{};
        char stamp[32];
        if (::localtime_r(&t, &local) &&
            std::strftime(stamp, sizeof(stamp), "%Y-%m-%d %H:%M:%S", &local))
            start = stamp;
    }
    // One busy core = 100%. Excludes waited-for children. No sleep or prior sample.
    const long double elapsedTicks = std::round(static_cast<long double>(host.uptime) * host.hz) - startTicks;
    const auto used = static_cast<long double>(userTicks) + kernelTicks;
    const auto cpu = percent(used, elapsedTicks);
    // AgentStatus.cpu is signed int64. Retain fractional precision in detail.
    const auto rawPct = elapsedTicks > 0 ? 100 * used / elapsedTicks : -1.L;
    const auto rounded = std::isfinite(rawPct) && rawPct >= 0 &&
        rawPct < static_cast<long double>(std::numeric_limits<std::int64_t>::max())
            ? std::llround(rawPct) : -1LL;
    std::ostringstream detail;
    detail.imbue(std::locale::classic());
    detail << "pid=" << expected << " ppid=" << ppid << " comm=" << role
           << " cpu_lifetime_pct=" << cpu << " mem_pct=" << percent(rss, host.totalKiB)
           << " rss_kib=" << rss << " vsz_kib=" << virtualBytes / 1024
           << " start=" << (start.empty() ? "unknown" : start)
           << " euid=" << euid << " state=" << field[3];
    // A malformed auxiliary value must not overflow the legacy varchar(255).
    auto text = detail.str();
    if (text.size() > 255) text = "cpu_lifetime_pct=" + cpu;
    return Sample{expected, "(" + std::string(role) + ")", field[3], start, rss, rounded, text};
}

inline std::optional<Sample> sample(pid_t pid, std::string_view role, const Host& host) {
    const auto base = "/proc/" + std::to_string(pid);
    std::ifstream stat(base + "/stat");
    std::string line;
    if (!std::getline(stat, line)) return std::nullopt;
    std::ifstream status(base + "/status");
    return parse(line, pid, role, host, effectiveUid(status));
}

// The collector owns an exclusive F_SETLK for the lifetime of its PID file.
// Only read the collector file. Closing another fd for S's file would drop S's lock.
inline std::optional<Sample> collector(const char* path, const Host& host) {
    struct File {
        int fd;
        ~File() { if (fd >= 0) ::close(fd); }
    } file{::open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK)};
    struct stat st{};
    if (file.fd < 0 || ::fstat(file.fd, &st) != 0 || !S_ISREG(st.st_mode))
        return std::nullopt;
    char buf[32];
    const auto n = ::read(file.fd, buf, sizeof(buf));
    if (n <= 0 || n >= static_cast<ssize_t>(sizeof(buf))) return std::nullopt;
    const auto stop = buf + n - (buf[n - 1] == '\n');
    pid_t pid{};
    auto parsed = std::from_chars(buf, stop, pid);
    if (parsed.ec != std::errc() || parsed.ptr != stop || pid <= 0) return std::nullopt;
    const auto owner = [&] {
        struct flock lock{};
        lock.l_type = F_RDLCK;
        lock.l_whence = SEEK_SET;
        return ::fcntl(file.fd, F_GETLK, &lock) == 0 &&
               lock.l_type == F_WRLCK && lock.l_pid == pid;
    };
    if (!owner()) return std::nullopt;
    auto result = sample(pid, "bdw_client", host);
    if (!owner()) return std::nullopt;
    return result;
}

} // namespace bdw_heartbeat
