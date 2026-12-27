#include "adapter_summary.h"

#include <iostream>
#include <vector>

namespace {
    using bdw_host::Adapters;
    using bdw_host::selectAdapters;
    using nlohmann::json;

    bool addresses() {
        sockaddr_in first{}, second{};
        first.sin_family = second.sin_family = AF_INET;
        inet_pton(AF_INET, "192.0.2.1", &first.sin_addr);
        inet_pton(AF_INET, "192.0.2.2", &second.sin_addr);
        sockaddr_in6 ipv6{};
        ipv6.sin6_family = AF_INET6;
        inet_pton(AF_INET6, "2001:db8::1", &ipv6.sin6_addr);
        sockaddr_ll link{};
        link.sll_family = AF_PACKET;
        link.sll_halen = 6;
        link.sll_addr[0] = 0x02;
        link.sll_addr[5] = 0xab;

        char dual[] = "bond0";
        char v6only[] = "eth0";
        char empty[] = "eth1";
        ifaddrs rows[6]{};
        for (auto &row : rows) {
            row.ifa_name = dual;
            row.ifa_flags = IFF_UP;
            row.ifa_next = &row + 1;
        }
        rows[0].ifa_addr = reinterpret_cast<sockaddr *>(&first);
        rows[1].ifa_addr = reinterpret_cast<sockaddr *>(&second);
        rows[2].ifa_addr = reinterpret_cast<sockaddr *>(&ipv6);
        rows[3].ifa_addr = reinterpret_cast<sockaddr *>(&link);
        rows[4].ifa_name = v6only;
        rows[4].ifa_addr = reinterpret_cast<sockaddr *>(&ipv6);
        rows[5].ifa_name = empty;
        rows[5].ifa_next = nullptr;
        const auto interfaces = bdw_host::readAdapters(rows);
        const auto result = selectAdapters(interfaces, {"eth0", "bond0", "eth1"});
        const auto pairs = json::parse(result.pairs);
        return result.text == "bond0 192.0.2.1 2001:db8::1 02:00:00:00:00:AB\neth0 2001:db8::1\neth1" &&
               pairs.size() == 3 && pairs["bond0"]["ip_addr"] == "192.0.2.1" &&
               pairs["bond0"]["mac_addr"] == "02:00:00:00:00:AB" &&
               pairs["eth0"]["ip_addr"] == "" && pairs["eth1"]["mac_addr"] == "";
    }

    bool noBusinessAddress() {
        char name[] = "eth0";
        sockaddr_in ipv4{};
        ipv4.sin_family = AF_INET;
        sockaddr_in6 ipv6{};
        ipv6.sin6_family = AF_INET6;
        inet_pton(AF_INET6, "fe80::1", &ipv6.sin6_addr);
        sockaddr_ll link{};
        link.sll_family = AF_PACKET;
        link.sll_halen = 6;
        ifaddrs rows[3]{};
        for (auto &row : rows) {
            row.ifa_name = name;
            row.ifa_flags = IFF_UP;
            row.ifa_next = &row + 1;
        }
        rows[0].ifa_addr = reinterpret_cast<sockaddr *>(&ipv4);
        rows[1].ifa_addr = reinterpret_cast<sockaddr *>(&ipv6);
        rows[2].ifa_addr = reinterpret_cast<sockaddr *>(&link);
        rows[2].ifa_next = nullptr;
        const auto interfaces = bdw_host::readAdapters(rows);
        const auto selected = selectAdapters(interfaces, {name});
        return selectAdapters(interfaces, {}).text.empty() && selected.text == "eth0 fe80::1" &&
               json::parse(selected.pairs)[name] == json({{"ip_addr", ""}, {"mac_addr", ""}});
    }

    bool primaryAddress() {
        char name[] = "bond0";
        sockaddr_in6 link{}, global{};
        link.sin6_family = global.sin6_family = AF_INET6;
        inet_pton(AF_INET6, "fe80::1", &link.sin6_addr);
        inet_pton(AF_INET6, "2001:db8::5", &global.sin6_addr);
        ifaddrs a{}, b{};
        a.ifa_next = &b;
        a.ifa_name = b.ifa_name = name;
        a.ifa_flags = b.ifa_flags = IFF_UP;
        a.ifa_addr = reinterpret_cast<sockaddr *>(&link);
        b.ifa_addr = reinterpret_cast<sockaddr *>(&global);
        return selectAdapters(bdw_host::readAdapters(&a), {}).text == "bond0 2001:db8::5";
    }

    bool longestPairs() {
        Adapters interfaces;
        std::unordered_set<std::string> configured;
        for (char character = 1; character <= 4; ++character) {
            const std::string name(IFNAMSIZ - 1, character);
            configured.insert(name);
            interfaces[name] = {true, false, true, "255.255.255.254", "", "02:00:00:00:00:01"};
        }
        const auto result = selectAdapters(interfaces, configured);
        return result.pairs.size() <= 1024 && json::parse(result.pairs).size() == 4;
    }

    bool specialNames() {
        Adapters interfaces;
        std::unordered_set<std::string> configured;
        for (const auto &name : std::vector<std::string>{u8"网卡", "eth\"0", "eth\\1", std::string(15, '\x01')}) {
            interfaces[name] = {true, false, true, "255.255.255.254", "", "02:00:00:00:00:01"};
            configured.insert(name);
        }
        interfaces["\xff"] = interfaces.at("eth\"0");
        const auto result = selectAdapters(interfaces, configured);
        const auto pairs = json::parse(result.pairs);
        return result.pairs.size() <= 1024 && pairs.size() == 4 &&
               std::all_of(configured.begin(), configured.end(), [&](const auto &key) { return pairs.contains(key); }) &&
               std::count(result.text.begin(), result.text.end(), '\n') == 3 &&
               selectAdapters({{"\xff", interfaces.at("\xff")}}, {}).text.empty();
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
    check("first address per family, MAC and missing fields", addresses());
    check("unspecified, link-local and zero MAC", noBusinessAddress());
    check("UTF-8 and JSON escaping", specialNames());
    check("prefer usable address over link-local", primaryAddress());
    check("maximum escaped pair length", longestPairs());
    const auto empty = selectAdapters({}, {"missing"});
    check("empty", empty.text.empty() && empty.pairs == "null");

    Adapters interfaces;
    for (const auto &name : {"lo", "docker0", "docker12", "podman0", "cni-podman0", "br-a123456789BC",
                             "veth123", "bond0", "br0", "eth0.20", "lan0"}) {
        interfaces[name] = {true, false, true, "192.0.2.1", "", ""};
    }
    interfaces["down"] = {false, false, true, "192.0.2.2", "", ""};
    interfaces["loop"] = {true, true, true, "192.0.2.3", "", ""};
    check("container names", bdw_host::containerAdapter("veth123") &&
          bdw_host::containerAdapter("br-a123456789BC") &&
          !bdw_host::containerAdapter("br-0123456789ag") &&
          !bdw_host::containerAdapter("docker-uplink") && !bdw_host::containerAdapter("br0"));
    const auto four = selectAdapters(interfaces, {});
    check("automatic selection", four.text == "bond0 192.0.2.1\nbr0 192.0.2.1\neth0.20 192.0.2.1\nlan0 192.0.2.1" &&
                                 four.pairs == "null");
    interfaces["z1"] = interfaces.at("lan0");
    const auto five = selectAdapters(interfaces, {"missing"});
    check("five candidates", five.text == four.text && five.pairs == "null");
    const auto prioritized = selectAdapters(interfaces, {"lo", "docker0", "missing"});
    const auto pairs = json::parse(prioritized.pairs);
    check("explicit container and loopback", prioritized.text ==
          "docker0 192.0.2.1\nlo 192.0.2.1\nbond0 192.0.2.1\nbr0 192.0.2.1" &&
          pairs.size() == 2 && pairs.contains("lo") && pairs.contains("docker0"));
    const auto configured = selectAdapters(interfaces, {"z1", "veth123", "down", "br0", "lan0"});
    const auto reordered = selectAdapters(interfaces, {"lan0", "br0", "down", "veth123", "z1"});
    check("four of five configured", configured.text ==
          "br0 192.0.2.1\ndown 192.0.2.2\nlan0 192.0.2.1\nveth123 192.0.2.1" &&
          json::parse(configured.pairs).size() == 4 && !json::parse(configured.pairs).contains("z1") &&
          configured.text == reordered.text && configured.pairs == reordered.pairs);
    return failures == 0 ? 0 : 1;
}
