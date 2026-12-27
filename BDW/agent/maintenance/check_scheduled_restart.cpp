#include "scheduled_restart.h"
#include <cassert>

using namespace std::chrono_literals;
using namespace bdw_update;
using Json=nlohmann::json;
using Role=RestartRole;

int main() {
    const auto start=std::chrono::steady_clock::time_point{};
    const Json opt={{"interval_seconds",86400},{"spread_seconds",0},
                    {"drain_ms",3500},{"retry_seconds",300}};
    auto schedule=[&](const Json& settings) {
        return ScheduledRestart(Json{{"scheduled_restart",settings}},"fixture-a",start);
    };
    ScheduledRestart legacy(Json::object(),"fixture-a",start);
    assert(!legacy.enabled() && legacy.waitFor(1s,start+48h)==1s);
    assert(!legacy.restarted(Role::Schedule,start+48h));
    assert(!schedule(0).enabled());
    assert(!schedule(Json{{"interval_seconds",0}}).enabled());
    for(auto it=opt.begin();it!=opt.end();++it) {
        Json incomplete=opt;
        incomplete.erase(it.key());
        assert(!schedule(incomplete).enabled());
    }
    auto invalid=[&](const char* name,Json value) {
        auto bad=opt;
        bad[name]=value;
        try { (void)schedule(bad); }
        catch(const std::invalid_argument&) {return;}
        assert(false);
    };
    invalid("interval_seconds",-1);
    invalid("drain_ms",0);
    invalid("spread_seconds",86401);
    invalid("retry_seconds",false);
    invalid("retry_seconds",0);
    invalid("retry_seconds",1.5);

    auto plan=schedule(opt);
    assert(plan.enabled() && plan.drain()==3500ms);
    const auto due=start+24h;
    assert(plan.due(due-1ms)==Role::None);
    assert(plan.waitFor(1s,due-100us)==1ms);
    assert(!plan.succeeded(Role::Schedule,due-1ms));
    assert(plan.due(due)==Role::Schedule);
    assert(!plan.succeeded(Role::Collector,due));
    assert(plan.defer(Role::Schedule,due));
    assert(plan.due(due+299s)==Role::None);
    assert(plan.waitFor(24h,due+290s)==10s);
    assert(!plan.succeeded(Role::Collector,due+299s));
    assert(plan.succeeded(Role::Schedule,due+300s));
    assert(plan.due(due+300s)==Role::Collector);
    assert(!plan.succeeded(Role::Schedule,due+300s));
    assert(plan.defer(Role::Collector,due+300s));
    assert(plan.waitFor(24h,due+310s)==290s);
    assert(plan.due(due+600s)==Role::Collector);
    assert(plan.defer(Role::Collector,due+600s));
    const auto late=due+2h;
    assert(plan.due(late)==Role::Collector);
    assert(plan.succeeded(Role::Collector,late));
    // Finishing C late cannot extend S's independent uptime.
    assert(plan.due(due+24h+300s-1ms)==Role::None);
    assert(plan.due(due+24h+300s)==Role::Schedule);
    assert(plan.succeeded(Role::Schedule,due+24h+300s));
    assert(plan.due(late+24h)==Role::Collector);

    // A whole-group upgrade also replaces the collector, consuming the
    // outstanding part of this cycle without a redundant restart.
    plan.reset(late+25h);
    assert(!plan.succeeded(Role::Collector,late+25h));
    assert(plan.due(late+49h)==Role::Schedule);

    auto repairedS=schedule(opt);
    assert(!repairedS.restarted(Role::None,start+1h));
    assert(repairedS.restarted(Role::Schedule,start+3h));
    assert(repairedS.due(due)==Role::Collector);
    assert(repairedS.succeeded(Role::Collector,due));
    assert(repairedS.waitFor(24h,due)==3h);
    assert(repairedS.due(due+3h)==Role::Schedule);

    auto repairedC=schedule(opt);
    assert(repairedC.restarted(Role::Collector,start+6h));
    assert(repairedC.succeeded(Role::Schedule,due));
    assert(repairedC.waitFor(24h,due)==6h);
    assert(repairedC.due(due+6h)==Role::Collector);

    auto delayed=schedule(opt);
    assert(delayed.defer(Role::Schedule,due));
    assert(delayed.restarted(Role::Schedule,due+5s));
    assert(delayed.due(due+5s)==Role::Collector);
    assert(delayed.defer(Role::Collector,due+5s));
    assert(delayed.restarted(Role::Collector,due+6s));
    assert(delayed.due(due+305s)==Role::None);

    // A collector operation selected before S was due may finish afterward.
    auto overlap=schedule(opt);
    assert(overlap.restarted(Role::Schedule,start+1s));
    assert(overlap.due(due)==Role::Collector);
    assert(overlap.succeeded(Role::Collector,due+2s));
    assert(overlap.due(due+2s)==Role::Schedule);
    assert(overlap.succeeded(Role::Schedule,due+2s));
    assert(overlap.waitFor(48h,due+2s)==24h);

    Json spread=opt;
    spread["spread_seconds"]=600;
    auto first=schedule(spread);
    auto second=schedule(spread);
    ScheduledRestart other(Json{{"scheduled_restart",spread}},"fixture-b",start);
    const auto firstWait=first.waitFor(48h,start);
    assert(firstWait>=24h && firstWait<=24h+600s);
    assert(firstWait==second.waitFor(48h,start));
    assert(firstWait!=other.waitFor(48h,start));
    assert(first.succeeded(Role::Schedule,start+firstWait));
    assert(first.succeeded(Role::Collector,start+firstWait));
    assert(first.waitFor(48h,start+firstWait)==24h);
}
