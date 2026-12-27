#pragma once

#include "decode.h"

#include <chrono>
#include <list>
#include <map>
#include <tuple>

namespace bdw::packet {

// One receiver owns this state for the lifetime of one interface generation.
class OutboundFlows {
    using Time = std::chrono::steady_clock::time_point;
    using Key = std::tuple<std::uint8_t, std::string, std::uint16_t, std::string, std::uint16_t>;
    struct State {
        Time last;
        std::optional<std::uint32_t> sequence;
        std::list<Key>::iterator position;
    };

    std::chrono::seconds idle_;
    std::size_t capacity_;
    std::list<Key> recent_;
    std::map<Key, State> flows_;

public:
    explicit OutboundFlows(unsigned idle_sec, std::size_t capacity = 4096)
        : idle_(idle_sec), capacity_(capacity) {}
    OutboundFlows(const OutboundFlows &) = delete;
    OutboundFlows &operator=(const OutboundFlows &) = delete;

    bool accept(const Tuple &t, const std::vector<std::string> &local_addresses,
                bool outgoing, Time now) {
        const bool tcp = t.protocol == IPPROTO_TCP;
        if (tcp ? (!outgoing || !t.syn_sequence) : t.protocol != IPPROTO_UDP) return false;
        const auto local = [&](const std::string &ip) {
            return std::find(local_addresses.begin(), local_addresses.end(), ip) != local_addresses.end();
        };
        if (local(t.src_ip) != outgoing || local(t.dst_ip) == outgoing) return false;
        if (!capacity_) return outgoing;

        // Both UDP directions touch the same entry. Only an outgoing first
        // observation is delivered, so replies need no separate direction flag.
        const Key key = outgoing ? Key{t.protocol, t.src_ip, t.src_port, t.dst_ip, t.dst_port}
                                 : Key{t.protocol, t.dst_ip, t.dst_port, t.src_ip, t.src_port};
        auto it = flows_.find(key);
        if (it != flows_.end()) {
            auto &state = it->second;
            const bool first = now - state.last >= idle_ || (tcp && state.sequence != t.syn_sequence);
            state.last = now;
            state.sequence = t.syn_sequence;
            recent_.splice(recent_.begin(), recent_, state.position);
            return outgoing && first;
        }

        // Lazy expiry: the oldest entry is expired if any entry is expired.
        // Reclaim at most one slot per insertion, without scanning the table.
        if (flows_.size() == capacity_) {
            flows_.erase(recent_.back());
            recent_.pop_back();
        }
        recent_.push_front(key);
        flows_.emplace(key, State{now, t.syn_sequence, recent_.begin()});
        return outgoing;
    }
};

} // namespace bdw::packet
