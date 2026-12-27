#pragma once

#include <cstddef>
#include <cstdint>
#include <istream>
#include <limits>
#include <locale>
#include <net/if.h>
#include <sstream>
#include <string>
#include <sys/utsname.h>
#include <unistd.h>

namespace bdw_host {
    inline std::string hostname(int (*read_name)(char *, std::size_t) = ::gethostname,
                                int (*read_system)(struct utsname *) = ::uname) {
        struct utsname system{};
        char name[sizeof(system.nodename)]{};
        if (read_name(name, sizeof(name)) == 0 && name[0] && name[sizeof(name) - 1] == '\0') {
            return std::string(name) + '\n';
        }
        if (read_system(&system) == 0 && system.nodename[0]) {
            return std::string(system.nodename) + '\n';
        }
        return {};
    }

    inline bool parse_counter(const std::string &token, std::uint64_t &value) {
        if (token.empty() || token.size() > 20) {
            return false;
        }
        std::uint64_t result = 0;
        for (const char ch : token) {
            if (ch < '0' || ch > '9') {
                return false;
            }
            const unsigned digit = ch - '0';
            if (result > (std::numeric_limits<std::uint64_t>::max() - digit) / 10) {
                return false;
            }
            result = result * 10 + digit;
        }
        value = result;
        return true;
    }

    inline bool read_traffic(std::istream &input, const std::string &name,
                             std::int64_t &rx, std::int64_t &tx) {
        if (name.empty() || name.size() >= IFNAMSIZ || name.find_first_of(" \t\r\n\v\f") != std::string::npos) {
            return false;
        }
        std::string line;
        while (std::getline(input, line)) {
            const auto start = line.find_first_not_of(" \t");
            // An alias may contain colons. Only the final colon separates the counters.
            const auto separator = line.rfind(':');
            if (start == std::string::npos || separator == std::string::npos ||
                line.compare(start, separator - start, name) != 0) {
                continue;
            }
            std::istringstream fields(line.substr(separator + 1));
            fields.imbue(std::locale::classic());
            std::string token;
            std::uint64_t counters[16];
            for (auto &counter : counters) {
                if (!(fields >> token) || !parse_counter(token, counter)) {
                    return false;
                }
            }
            if (fields >> token || fields.bad()) {
                return false;
            }
            // Each direction has eight fields, starting with the byte count.
            // The receiver stores both byte counts in signed 64-bit columns.
            constexpr auto limit = static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max());
            if (counters[0] > limit || counters[8] > limit) {
                return false;
            }
            rx = static_cast<std::int64_t>(counters[0]);
            tx = static_cast<std::int64_t>(counters[8]);
            return true;
        }
        return false;
    }
}
