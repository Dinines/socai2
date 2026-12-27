#pragma once

#include <algorithm>
#include <arpa/inet.h>
#include <cstdio>
#include <ifaddrs.h>
#include <map>
#include <memory>
#include <net/if.h>
#include <linux/if_packet.h>
#include <string>
#include <string_view>
#include <unordered_set>

#include <nlohmann/json.hpp>

namespace bdw_host {
    struct AdapterSummary {
        std::string text;
        std::string pairs;
    };

    struct Adapter {
        bool up = false;
        bool loopback = false;
        bool business_address = false;
        std::string ipv4;
        std::string ipv6;
        std::string mac;
        bool routed_v4 = false;
        bool routed_v6 = false;
    };

    using Adapters = std::map<std::string, Adapter>;

    inline std::string adapterMac(const sockaddr_ll &link) {
        const auto *bytes = link.sll_addr;
        if (link.sll_halen != 6 || std::all_of(bytes, bytes + 6, [](auto byte) { return byte == 0; })) {
            return {};
        }
        char mac[18];
        std::snprintf(mac, sizeof(mac), "%02X:%02X:%02X:%02X:%02X:%02X",
                      bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5]);
        return mac;
    }

    inline Adapters readAdapters(const ifaddrs *entries) {
        Adapters interfaces;
        for (auto entry = entries; entry; entry = entry->ifa_next) {
            if (!entry->ifa_name || !entry->ifa_name[0]) {
                continue;
            }
            auto &adapter = interfaces[entry->ifa_name];
            adapter.up = entry->ifa_flags & IFF_UP;
            adapter.loopback = entry->ifa_flags & IFF_LOOPBACK;
            const auto *address = entry->ifa_addr;
            if (!address) {
                continue;
            }
            char text[INET6_ADDRSTRLEN];
            if (address->sa_family == AF_INET) {
                const auto &ip = reinterpret_cast<const sockaddr_in *>(address)->sin_addr;
                const auto number = ntohl(ip.s_addr);
                if (!number || number == INADDR_BROADCAST || IN_MULTICAST(number) ||
                    !inet_ntop(AF_INET, &ip, text, sizeof(text))) {
                    continue;
                }
                const bool usable = (number >> 24) != 127 && (number >> 16) != 0xa9fe;
                if (adapter.ipv4.empty() || (usable && !adapter.routed_v4)) {
                    adapter.ipv4 = text;
                    adapter.routed_v4 = usable;
                }
                adapter.business_address |= usable;
            } else if (address->sa_family == AF_INET6) {
                const auto &ip = reinterpret_cast<const sockaddr_in6 *>(address)->sin6_addr;
                if (IN6_IS_ADDR_UNSPECIFIED(&ip) || IN6_IS_ADDR_MULTICAST(&ip) ||
                    !inet_ntop(AF_INET6, &ip, text, sizeof(text))) {
                    continue;
                }
                const bool usable = !IN6_IS_ADDR_LOOPBACK(&ip) && !IN6_IS_ADDR_LINKLOCAL(&ip);
                if (adapter.ipv6.empty() || (usable && !adapter.routed_v6)) {
                    adapter.ipv6 = text;
                    adapter.routed_v6 = usable;
                }
                adapter.business_address |= usable;
            } else if (address->sa_family == AF_PACKET) {
                adapter.mac = adapterMac(*reinterpret_cast<const sockaddr_ll *>(address));
            }
        }
        return interfaces;
    }

    inline Adapters readAdapters() {
        ifaddrs *entries = nullptr;
        if (getifaddrs(&entries) != 0) {
            return {};
        }
        const std::unique_ptr<ifaddrs, decltype(&freeifaddrs)> owner(entries, freeifaddrs);
        return readAdapters(owner.get());
    }

    inline bool containerAdapter(std::string_view name) {
        if (name.substr(0, 4) == "veth") {
            return true;
        }
        if (name.size() == 15 && name.substr(0, 3) == "br-") {
            return name.find_first_not_of("0123456789abcdefABCDEF", 3) == std::string_view::npos;
        }
        for (std::string_view prefix : {"docker", "podman", "cni-podman"}) {
            if (name.substr(0, prefix.size()) == prefix && name.size() > prefix.size() &&
                name.find_first_not_of("0123456789", prefix.size()) == std::string_view::npos) {
                return true;
            }
        }
        return false;
    }

    inline AdapterSummary selectAdapters(const Adapters &interfaces,
                                         const std::unordered_set<std::string> &configured) {
        AdapterSummary summary;
        nlohmann::json pairs;
        unsigned count = 0;
        for (bool explicit_choice : {true, false}) {
            for (const auto &[name, adapter] : interfaces) {
                if (count == 4) {
                    break;
                }
                if (configured.count(name) != explicit_choice || name.empty() || name.size() >= IFNAMSIZ) {
                    continue;
                }
                if (!explicit_choice && (!adapter.up || !adapter.business_address ||
                                         adapter.loopback || name == "lo" || containerAdapter(name))) {
                    continue;
                }

                // Linux interface names are byte strings. Skip names that cannot round-trip through JSON.
                std::string label;
                try {
                    label = nlohmann::json(name).dump();
                } catch (const nlohmann::json::type_error &) {
                    continue;
                }
                if (count++) {
                    summary.text += '\n';
                }
                summary.text += label.substr(1, label.size() - 2);
                for (const auto *value : {&adapter.ipv4, &adapter.ipv6, &adapter.mac}) {
                    if (!value->empty()) {
                        summary.text += " " + *value;
                    }
                }
                if (explicit_choice) {
                    pairs[name] = {{"ip_addr", adapter.ipv4}, {"mac_addr", adapter.mac}};
                }
            }
        }
        // Four IFNAMSIZ-bounded keys, IPv4 strings and six-byte MACs fit even with JSON escaping.
        summary.pairs = pairs.dump();
        return summary;
    }

    inline AdapterSummary summarizeAdapters(const std::unordered_set<std::string> &configured) {
        return selectAdapters(readAdapters(), configured);
    }
}
