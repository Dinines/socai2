#pragma once

#include "exec_record.h"
#include <cstddef>
#include <list>
#include <string>
#include <utility>

namespace bdw_commands {

// Owned by one exec consumer. The caller supplies only matches, with evidence
// already redacted, and flushes before closing that consumer's alert queue.
template<class Alert>
class ExecMerge {
    static constexpr unsigned long long window_ns = 350'000'000ULL;
    static constexpr std::size_t capacity = 128;

    struct Pending {
        bdw_exec_identity owner;
        unsigned long long time_ns;
        Alert report;
        std::string required_rule;
    };
    std::list<Pending> pending_;

    static bool known(const bdw_exec_identity& id) {
        return id.pid != 0 && id.started_ns != 0;
    }

    static bool replaces(const bdw_exec_meta& meta, const Pending& earlier) {
        if (meta.time_ns < earlier.time_ns) return false;
        // chain[0] also covers a shell replacing itself via exec. Never
        // bridge a missing parent or infer ancestry from a shared parent.
        const auto* previous = &meta.chain[0];
        for (const auto& id : meta.chain) {
            if (!known(id) || id.started_ns > previous->started_ns) break;
            if (id.pid == earlier.owner.pid) {
                // A child already alive before the launcher's exec belongs
                // to its previous image. It cannot explain this launch.
                return id.started_ns == earlier.owner.started_ns &&
                       (&id == &meta.chain[0] || previous->started_ns >= earlier.time_ns);
            }
            previous = &id;
        }
        return false;
    }

public:
    template<class Emit>
    void accept(const bdw_exec_meta& meta, Alert report, bool wrapper, Emit&& emit,
                std::string rule = {}, bool forwarding = false) {
        expire(meta.time_ns, emit);
        if (!meta.time_ns || !known(meta.chain[0])) {
            emit(std::move(report));
            return;
        }
        // A nested wrapper supersedes its own outer wrapper. It will still
        // be emitted if no more specific match follows. Non-launchers never wait.
        // A specific match carried by a launcher is replaced only when
        // the descendant matches the same rule. Never drop a different IOC.
        pending_.remove_if([&](const Pending& p) {
            return (p.required_rule.empty() || p.required_rule==rule) && replaces(meta,p);
        });
        if (!wrapper && (!forwarding || rule.empty())) {
            emit(std::move(report));
            return;
        }
        if (pending_.size() == capacity) {
            emit(std::move(pending_.front().report));
            pending_.pop_front();
        }
        pending_.push_back({meta.chain[0], meta.time_ns, std::move(report),
                            wrapper ? std::string{} : std::move(rule)});
    }

    template<class Emit>
    void expire(unsigned long long now_ns, Emit&& emit) {
        // Different CPUs can deliver timestamps out of order. Avoid unsigned
        // wrap and don't rely on the front entry being the oldest by time.
        for (auto it = pending_.begin(); it != pending_.end();) {
            if (now_ns >= it->time_ns && now_ns - it->time_ns >= window_ns) {
                emit(std::move(it->report));
                it = pending_.erase(it);
            } else {
                ++it;
            }
        }
    }

    template<class Emit>
    void flush(Emit&& emit) {
        while (!pending_.empty()) {
            emit(std::move(pending_.front().report));
            pending_.pop_front();
        }
    }
};

} // namespace bdw_commands
