#include "host_info.h"

#include <algorithm>
#include <iostream>

namespace {
    int fail_name(char *, std::size_t) {
        return -1;
    }

    int truncated_name(char *buffer, std::size_t size) {
        std::fill_n(buffer, size, 'x');
        return 0;
    }

    int fail_system(struct utsname *) {
        return -1;
    }

    int fallback_system(struct utsname *system) {
        system->nodename[0] = 'x';
        return 0;
    }

    bool hostname_matches() {
        struct utsname system{};
        char name[sizeof(system.nodename)]{};
        if (::gethostname(name, sizeof(name)) != 0 || ::uname(&system) != 0) {
            return false;
        }
        return bdw_host::hostname() == std::string(name) + '\n' &&
               bdw_host::hostname(fail_name) == std::string(system.nodename) + '\n';
    }

    bool traffic_matches(const std::string &rows, const std::string &name,
                         std::int64_t expected_rx, std::int64_t expected_tx) {
        std::istringstream input(rows);
        std::int64_t rx = 1;
        std::int64_t tx = 2;
        return bdw_host::read_traffic(input, name, rx, tx) &&
               rx == expected_rx && tx == expected_tx;
    }

    bool rejected(const std::string &rows, const std::string &name = "dev") {
        std::istringstream input(rows);
        std::int64_t rx = 1;
        std::int64_t tx = 2;
        return !bdw_host::read_traffic(input, name, rx, tx) && rx == 1 && tx == 2;
    }
}

int main() {
    int failures = 0;
    const auto check = [&](const char *label, bool passed) {
        std::cout << (passed ? "PASS " : "FAIL ") << label << '\n';
        if (!passed) {
            ++failures;
        }
    };

    check("hostname", hostname_matches());
    check("fallback", bdw_host::hostname(fail_name, fallback_system) == "x\n");
    check("truncated", bdw_host::hostname(truncated_name, fallback_system) == "x\n");
    check("unavailable", bdw_host::hostname(fail_name, fail_system).empty());

    const std::string fields = " 1 2 3 4 5 6 7 4294967296 9 10 11 12 13 14 15";
    const std::string row = "dev: 9223372036854775807" + fields;
    const std::string rows = "  dev1: 0" + fields + "\n\tdev:1: 7" + fields + "\n " + row;
    check("exact", traffic_matches(rows, "dev", INT64_MAX, 4294967296ULL));
    check("alias", traffic_matches(rows, "dev:1", 7, 4294967296ULL));
    check("missing", rejected(rows, "de") && rejected(rows, "dev12") && rejected(""));
    check("tx_max", traffic_matches("dev: 0 1 2 3 4 5 6 7 9223372036854775807 9 10 11 12 13 14 15",
                                    "dev", 0, INT64_MAX));
    check("zero", traffic_matches("a: 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n", "a", 0, 0));
    const std::string longest(IFNAMSIZ - 1, 'a');
    check("length", traffic_matches(longest + ": 0" + fields, longest, 0, 4294967296ULL) &&
                    rejected(longest + "a: 0" + fields, longest + "a") && rejected(row, ""));
    check("short", rejected("dev: 1 2") && rejected(row.substr(0, row.size() - 3)));
    check("extra", rejected(row + " 1") && rejected(row + " bad"));
    check("invalid", rejected("dev: -1" + fields) && rejected("dev: +1" + fields) &&
                     rejected("dev: 1x" + fields) && rejected(row + "x") &&
                     rejected("dev: 0 1 2 3 4 5 6 7 -1 9 10 11 12 13 14 15"));
    check("range", rejected("dev: 9223372036854775808" + fields) &&
                   rejected("dev: 0 1 2 3 4 5 6 7 9223372036854775808 9 10 11 12 13 14 15"));
    check("overflow", rejected("dev: 18446744073709551616" + fields) &&
                      rejected("dev: 000000000000000000000" + fields));
    return failures == 0 ? 0 : 1;
}
