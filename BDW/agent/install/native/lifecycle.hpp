#pragma once

#include <algorithm>
#include <array>
#include <regex>
#include <set>
#include <string>

namespace bdw_install {
inline bool taskId(const std::string& id) {
    if(id.size()!=36)return false;
    for(size_t i=0;i<id.size();++i) {
        if(i==8 || i==13 || i==18 || i==23) {
            if(id[i]!='-')return false;
        } else if(!((id[i]>='0' && id[i]<='9') || (id[i]>='a' && id[i]<='f')))return false;
    }
    return true;
}

// Use the same family, numeric ordering and rc ordering as the manager.
inline bool newer(const std::string& next,const std::string& prior) {
    static const std::regex pattern(
        R"(^[ce]bpf([0-9]{1,6})\.([0-9]{1,6})(?:\.([0-9]{1,6}))?(?:-rc\.([0-9]{1,6}))?$)");
    std::smatch a,b;
    if(next.substr(0,4)!=prior.substr(0,4) ||
       !std::regex_match(next,a,pattern) || !std::regex_match(prior,b,pattern))return false;
    const auto rank=[](const std::smatch& m) {
        return std::array<int,4>{std::stoi(m[1]),std::stoi(m[2]),m[3].matched?std::stoi(m[3]):0,
                                 m[4].matched?std::stoi(m[4]):1000000};
    };
    return rank(a)>rank(b);
}
inline bool releaseFiles(const std::set<std::string>& names,bool workers) {
    return names.count("bdw_client") && names.count("bdw_sch") &&
           (workers ? names.size()==2 : names.size()==3 && names.count("bdw_shell"));
}

// Only bdwctl may opt into recovery. Installation, verification, account
// changes, restart and removal all keep the stricter completion check.
enum class Access { Settled, Inspect, Recover };
inline Access accessFor(const std::string& action) {
    if(action=="status" || action=="stop")return Access::Inspect;
    return action=="start" ? Access::Recover : Access::Settled;
}

struct Progress {
    std::string phase,task,previous,from,to,package;
    bool pending;
    bool settled() const {
        return !pending && (phase=="succeeded" || phase=="rolled_back" || phase=="failed");
    }
    bool validNames() const {
        return taskId(task) && task!=previous && (previous=="base" || taskId(previous));
    }
    bool matches(const std::string& active,const std::string& build,
                 const std::string& installedPackage) const {
        if(!settled() || !validNames())return false;
        if(phase=="succeeded")
            return active==task && build==to && package==installedPackage && newer(to,from);
        // A failed download may have no target directory at all.
        return active==previous && build==from;
    }
    bool allowsOpen(Access access,bool updates,const std::string& stage,
                    const std::string& reason="") const {
        if(access==Access::Settled || settled() || !validNames() ||
           (access==Access::Recover && !updates))return false;
        if(!pending && !stage.empty())return false;
        if(phase=="claimed")return !pending || stage=="verified" || stage=="failed";
        if(phase=="verified")return !pending || stage=="switching" || stage=="failed";
        if(phase=="switching" && stage=="failed")return reason=="expired_before_stop";
        if(phase=="switching" || phase=="confirming")
            return !pending || stage=="rolled_back" || stage=="rollback_failed" ||
                   stage==(phase=="switching" ? "confirming" : "succeeded");
        return access==Access::Inspect && phase=="rollback_failed" && !pending;
    }
    bool openMatches(const std::string& active,const std::string& build,
                     const std::string& installedPackage,const std::string& stage) const {
        // A crash can leave the pointer on either side of an atomic switch.
        // Before the switch, only the previous release is legitimate.
        if(active==previous)return build==from && stage!="succeeded";
        return (phase=="switching" || phase=="confirming" || phase=="rollback_failed") &&
               stage!="rolled_back" && stage!="failed" && active==task && build==to &&
               installedPackage==package && newer(to,from);
    }
};
} // namespace bdw_install
