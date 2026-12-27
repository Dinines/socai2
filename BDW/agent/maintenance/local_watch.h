#pragma once
#include <nlohmann/json.hpp>
#include <chrono>
#include <cmath>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <limits>
#include <poll.h>
#include <sstream>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

namespace bdw_update {

// A child-specific fault is the only condition eligible for local replacement.
// Broken shared configuration or ambiguous ownership is a group failure.
enum class Fault { None, Schedule, Collector, Group };

// Keep the existing memory limits and KiB units. Scope all checks to our two
// unreaped children; a stale PID file must never redirect supervision.
struct MemoryLimits {
    long maxKiB=1048576;
    float fraction=0.2f;

    bool apply(const nlohmann::json& cfg) {
        if(!cfg.is_object())return false;
        auto next=*this;
        try {
            if(cfg.contains("max_kb")) {
                const auto& value=cfg.at("max_kb");
                if(value.is_string()){
                    const auto text=value.get<std::string>();
                    size_t end=0;
                    next.maxKiB=std::stol(text,&end);
                    if(end!=text.size())return false;
                } else next.maxKiB=value.get<long>();
            }
            if(cfg.contains("max_perc")) {
                const auto& value=cfg.at("max_perc");
                if(value.is_string()){
                    const auto text=value.get<std::string>();
                    size_t end=0;
                    next.fraction=std::stof(text,&end);
                    if(end!=text.size())return false;
                } else next.fraction=value.get<float>();
            }
        } catch(const std::exception&){return false;}
        if(next.maxKiB<0 || !std::isfinite(next.fraction) || next.fraction<0)return false;
        *this=next;
        return true;
    }
    bool accepts(long rssKiB,long totalKiB) const {
        return rssKiB>=0 && rssKiB<=maxKiB &&
               (totalKiB<=0 || rssKiB<=totalKiB*fraction);
    }
};

inline long residentKiB(const std::string& stat,long pageSize) {
    // comm can contain spaces or parentheses. The first token after ')' is field 3.
    const auto end=stat.rfind(')');
    if(end==std::string::npos || pageSize<1024)return -1;
    std::istringstream in(stat.substr(end+1));
    std::string skip;
    for(int i=3;i<24;i++)if(!(in>>skip))return -1;
    long pages;
    if(!(in>>pages) || pages<0 || pages>std::numeric_limits<long>::max()/(pageSize/1024))return -1;
    return pages*(pageSize/1024);
}

class LocalWatch {
    using Clock=std::chrono::steady_clock;
    using Path=std::filesystem::path;
    Clock::time_point due_{};
    Path work_;
    MemoryLimits limits_;
    long totalKiB_=0;
    struct stat loaded_{};
    bool haveLimits_=false;

    bool refresh(Clock::time_point deadline) {
        // The writer locks the stable directory and replaces the JSON atomically.
        // A busy writer must not stall stop handling or the next PID/RSS check.
        struct Directory {
            int fd;
            ~Directory(){if(fd>=0)::close(fd);}
        } dir{::open(work_.c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW)};
        if(dir.fd<0)return false;
        while(::flock(dir.fd,LOCK_SH|LOCK_NB)!=0) {
            if(errno!=EWOULDBLOCK || haveLimits_ || Clock::now()>=deadline)return false;
            if(::poll(nullptr,0,20)<0)return false;
        }
        const auto cfg=work_/"client-config.json";
        struct stat s{};
        if(::lstat(cfg.c_str(),&s)!=0 || !S_ISREG(s.st_mode))return false;
        if(haveLimits_ && loaded_.st_dev==s.st_dev && loaded_.st_ino==s.st_ino &&
           loaded_.st_size==s.st_size && loaded_.st_mtim.tv_sec==s.st_mtim.tv_sec &&
           loaded_.st_mtim.tv_nsec==s.st_mtim.tv_nsec)return true;
        std::ifstream in(cfg);
        if(!in)return false;
        const auto data=nlohmann::json::parse(in,nullptr,false);
        if(!limits_.apply(data))return false;
        loaded_=s;
        haveLimits_=true;
        return true;
    }
    bool inspect(const char* path,pid_t expected) const {
        std::ifstream pidFile(path);
        pid_t actual=0;
        if(expected<=0 || !(pidFile>>actual) || actual!=expected)return false;
        std::ifstream input("/proc/"+std::to_string(expected)+"/stat");
        std::string line;
        if(!std::getline(input,line))return false;
        return limits_.accepts(residentKiB(line,::sysconf(_SC_PAGESIZE)),totalKiB_);
    }
public:
    void reset(const Path& work) {
        work_=work;
        due_={};
        haveLimits_=false;
        limits_={};
        totalKiB_=0;
        std::ifstream info("/proc/meminfo");
        std::string label;
        if(info>>label && label=="MemTotal:")info>>totalKiB_;
    }
    Fault fault(pid_t collector,pid_t scheduler,Clock::time_point deadline={}) {
        const auto now=Clock::now();
        if(now<due_)return Fault::None;
        if(!refresh(deadline) && !haveLimits_)return Fault::Group;
        const bool c=inspect("/var/run/bdw_client.pid",collector);
        const bool s=inspect("/var/run/bdw_sch.pid",scheduler);
        if(!c || !s)return !c && !s ? Fault::Group : c ? Fault::Schedule : Fault::Collector;
        due_=now+std::chrono::seconds(20);
        return Fault::None;
    }
    bool check(pid_t collector,pid_t scheduler,Clock::time_point deadline={}) {
        return fault(collector,scheduler,deadline)==Fault::None;
    }
};
} // namespace bdw_update
