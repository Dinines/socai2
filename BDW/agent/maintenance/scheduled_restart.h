#pragma once

#include <nlohmann/json.hpp>
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string_view>

namespace bdw_update {

enum class RestartRole { None, Schedule, Collector };

// Owned only by the supervisor loop. No worker interaction, external calls or
// wall-clock deadlines. The caller must confirm the replacement before success.
class ScheduledRestart {
    using Clock = std::chrono::steady_clock;
    using Time = Clock::time_point;
    using Seconds = std::chrono::seconds;
    using Millis = std::chrono::milliseconds;
    Seconds interval_{0}, offset_{0}, retry_{0};
    Millis drain_{0};
    Time scheduleDue_{},collectorDue_{};
    bool scheduleDeferred_=false;

    Time nextCheck() const {
        // Restarting C also requires draining S. A failed S drain is a
        // shared retry gate, not a change to C's own scheduled deadline.
        return scheduleDeferred_ ? scheduleDue_ : std::min(scheduleDue_,collectorDue_);
    }
    bool eligible(RestartRole role,Time now) const {
        if(!enabled())return false;
        if(role==RestartRole::Schedule)return now>=scheduleDue_;
        // S may have become due while we were checking or replacing C.
        // Accept the result for C if it was eligible when its work started.
        return role==RestartRole::Collector && !scheduleDeferred_ &&
               now>=collectorDue_ && collectorDue_<scheduleDue_;
    }

    static uint32_t field(const nlohmann::json& value, uint32_t high) {
        if(!value.is_number_integer() || value<0 || value>high)
            throw std::invalid_argument("invalid scheduled_restart setting");
        return value.get<uint32_t>();
    }
    static Seconds skew(std::string_view agent, uint32_t spread) {
        // Stable across builds, unlike implementation-defined std::hash.
        uint32_t hash=2166136261u;
        for(unsigned char byte:agent)hash=(hash^byte)*16777619u;
        return Seconds(hash % (spread+1u));
    }
public:
    ScheduledRestart(const nlohmann::json& cfg,std::string_view agent,Time now=Clock::now()) {
        if(!cfg.contains("scheduled_restart"))return;
        const auto& opt=cfg.at("scheduled_restart");
        if(opt.is_number_integer() && opt==0)return;
        if(!opt.is_object())throw std::invalid_argument("invalid scheduled_restart");
        constexpr uint32_t maxSeconds=std::numeric_limits<int32_t>::max();
        if(!opt.contains("interval_seconds"))return;
        const auto interval=field(opt.at("interval_seconds"),maxSeconds);
        if(interval==0)return;
        if(!opt.contains("spread_seconds") || !opt.contains("retry_seconds") ||
           !opt.contains("drain_ms"))return;
        if(opt.size()!=4 || agent.empty())
            throw std::invalid_argument("invalid scheduled_restart policy");
        const auto spread=field(opt.at("spread_seconds"),interval);
        const auto retry=field(opt.at("retry_seconds"),maxSeconds);
        const auto drain=field(opt.at("drain_ms"),3600000);
        if(retry==0 || drain==0)
            throw std::invalid_argument("invalid scheduled_restart deadline");
        interval_=Seconds(interval);
        offset_=skew(agent,spread);
        retry_=Seconds(retry);
        drain_=Millis(drain);
        reset(now);
    }
    bool enabled() const {return interval_.count()!=0;}
    Millis drain() const {return drain_;}

    // Call once on initial readiness or after a successful whole-group switch
    // or rollback. Do not reset on one child's recovery or a failed download.
    void reset(Time now=Clock::now()) {
        if(!enabled())return;
        scheduleDue_=collectorDue_=now+interval_+offset_;
        scheduleDeferred_=false;
    }
    // A single worker may have recovered before its own planned deadline.
    // Start only that worker's next continuous runtime interval.
    bool restarted(RestartRole role,Time now=Clock::now()) {
        if(!enabled())return false;
        if(role==RestartRole::Schedule) {
            scheduleDue_=now+interval_;
            scheduleDeferred_=false;
        } else if(role==RestartRole::Collector) {
            collectorDue_=now+interval_;
        } else return false;
        return true;
    }
    RestartRole due(Time now=Clock::now()) const {
        if(!enabled() || now<nextCheck())return RestartRole::None;
        return now>=scheduleDue_ ? RestartRole::Schedule : RestartRole::Collector;
    }
    Millis waitFor(Millis upperBound,Time now=Clock::now()) const {
        if(!enabled())return upperBound;
        const auto next=nextCheck();
        if(now>=next)return Millis::zero();
        return std::min(upperBound,std::chrono::ceil<Millis>(next-now));
    }
    bool defer(RestartRole role,Time now=Clock::now()) {
        if(!eligible(role,now))return false;
        if(role==RestartRole::Schedule) {
            scheduleDue_=now+retry_;
            scheduleDeferred_=true;
        } else collectorDue_=now+retry_;
        return true;
    }
    bool succeeded(RestartRole role,Time now=Clock::now()) {
        return eligible(role,now) && restarted(role,now);
    }
};

} // namespace bdw_update
