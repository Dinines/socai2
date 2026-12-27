#pragma once
#include "poll_update.h"
#include "local_watch.h"
#include <csignal>
#include <fcntl.h>
#include <filesystem>
#include <poll.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

namespace bdw_update {
namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;
using Millis = std::chrono::milliseconds;
inline volatile sig_atomic_t stopRequested = 0;
inline void requestStop(int) { stopRequested = 1; }

inline std::string newIdentity() {
    unsigned char bytes[16];
    detail::require(RAND_bytes(bytes, sizeof(bytes)) == 1);
    return detail::encodeHex(bytes, sizeof(bytes));
}

// A private, non-discoverable socket and an unreaped child bind each READY
// to the exact process launched from the selected release.
class Child {
    pid_t pid_ = -1;
    int fd_ = -1;
    bool clean_ = true;
    std::string expected_, instance_;
    const char* name_;
public:
    explicit Child(const char* name) : name_(name) {}
    Child(const Child&) = delete;
    Child& operator=(const Child&) = delete;
    ~Child() { disconnect(); }
    void disconnect() {
        if (fd_ >= 0) ::close(fd_);
        fd_ = -1;
    }
    bool clean() const { return clean_; }
    pid_t pid() const { return pid_; }
    pollfd exitEvent() const { return {fd_,0,0}; }
    void requestExit() {
        if (alive() && !send("STOP")) disconnect();
    }
    bool alive() {
        if (pid_ < 0) return false;
        pid_t result;
        int status=0;
        do { result = ::waitpid(pid_, &status, WNOHANG); } while (result < 0 && errno == EINTR);
        if (result == 0) return true;
        if (result == pid_ || (result < 0 && errno == ECHILD)) {
            clean_=result==pid_ && WIFEXITED(status) && WEXITSTATUS(status)==0;
            pid_ = -1;
            disconnect();
        }
        return false;
    }
    void launch(const fs::path& release, const fs::path& work, const std::string& version, bool paused) {
        detail::require(pid_ == -1 && fd_ == -1 && !stopRequested);
        expected_ = "READY " + std::string(name_) + " " + version;
        instance_=newIdentity();
        const auto exe = release / name_;
        int pair[2];
        detail::require(::socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, pair)==0);
        const auto fd = std::to_string(pair[1]);
        const auto pid = ::fork();
        if (pid == 0) {
            ::close(pair[0]);
            ::signal(SIGTERM, SIG_DFL);
            ::signal(SIGINT, SIG_DFL);
            if (::chdir(work.c_str()) || ::fcntl(pair[1], F_SETFD, 0) ||
                ::setenv("BDW_CONTROL_FD",fd.c_str(),1) ||
                ::setenv("BDW_START_PAUSED",paused ? "1":"0",1)) ::_exit(126);
            ::execl(exe.c_str(),name_,work.c_str(),static_cast<char*>(nullptr));
            ::_exit(127);
        }
        ::close(pair[1]);
        if (pid < 0) { ::close(pair[0]); throw std::runtime_error("fork"); }
        fd_=pair[0];
        clean_=false;
        pid_=pid;
    }
    bool send(const char* msg) const {
        const auto n=std::strlen(msg);
        return fd_>=0 && ::send(fd_,msg,n,MSG_DONTWAIT|MSG_NOSIGNAL)==static_cast<ssize_t>(n);
    }
    bool expect(const std::string& what, Clock::time_point end, bool late=false) {
        while (!stopRequested && alive()) {
            auto millis=std::chrono::duration_cast<Millis>(end-Clock::now()).count();
            if (millis<=0) return false;
            pollfd socket{fd_, POLLIN, 0};
            const auto result=::poll(&socket,1,static_cast<int>(std::min<int64_t>(millis,200)));
            if ((result<0 && errno==EINTR) || !result) continue;
            if (result<0 || !(socket.revents&POLLIN)) return false;
            char data[320];
            const auto n=::recv(fd_,data,sizeof(data),MSG_DONTWAIT|MSG_TRUNC);
            if (n<=0 || n>static_cast<ssize_t>(sizeof(data))) return false;
            const std::string message(data,n);
            if (late && (message=="PAUSED" || message=="DRAINED")) continue;
            return message==what && alive();
        }
        return false;
    }
    bool ready(Clock::time_point end) { return expect(expected_,end); }
    bool pause(Clock::time_point end) {
        return send("PAUSE") && expect("PAUSED",end) && expect("DRAINED",end);
    }
    bool resume(Clock::time_point end) { return send("RESUME") && expect(expected_,end,true); }
    void identify(Json& ids) const { ids[name_]=instance_; }
};

class Group {
    Child collector_{"bdw_client"}, schedule_{"bdw_sch"};
    Millis timeout_;
    LocalWatch watch_;
    bool schedulePaused_=false, collectorPaused_=false;
    Child& affected(Fault fault) {
        detail::require(fault==Fault::Schedule || fault==Fault::Collector);
        return fault==Fault::Schedule ? schedule_ : collector_;
    }
public:
    explicit Group(Millis timeout) : timeout_(timeout) {}
    bool healthy() {
        return collector_.alive() && schedule_.alive() &&
               watch_.check(collector_.pid(),schedule_.pid());
    }
    Fault idleFault() {
        if(collectorPaused_ || schedulePaused_)return Fault::Group;
        const bool c=collector_.alive(), s=schedule_.alive();
        if (!s || !c) return !s && !c ? Fault::Group : s ? Fault::Collector : Fault::Schedule;
        // Socket HUP may precede waitpid. Do not replace the PID until stopOne
        // has actually reaped it. No signal is sent using a PID file.
        pollfd exits[]{collector_.exitEvent(),schedule_.exitEvent()};
        int count;
        do { count=::poll(exits,2,0); } while(count<0 && errno==EINTR);
        if(count<0 || count==2)return Fault::Group;
        if(count)return exits[0].revents ? Fault::Collector : Fault::Schedule;
        return watch_.fault(collector_.pid(),schedule_.pid());
    }
    // Separate stop/start operations are also usable after an explicit drain
    // for same-release maintenance. A switch still owns the complete group.
    bool stopOne(Fault role,bool requireClean=false) {
        auto& child=affected(role);
        child.requestExit();
        const auto end=Clock::now()+timeout_;
        while(child.alive()) {
            if(stopRequested || Clock::now()>=end)return false;
            ::poll(nullptr,0,30);
        }
        // Only release the pause after waitpid has consumed this exact child.
        if(role==Fault::Schedule)schedulePaused_=false;
        else collectorPaused_=false;
        return !requireClean || child.clean();
    }
    bool startOne(Fault role,const fs::path& release,const fs::path& work,const std::string& version) {
        auto& child=affected(role);
        auto& peer=role==Fault::Schedule ? collector_ : schedule_;
        if(stopRequested || child.alive() || !peer.alive())return false;
        const auto end=Clock::now()+timeout_;
        child.launch(release,work,version,false);
        if(!child.ready(end))return false;
        if(role==Fault::Schedule)schedulePaused_=false;
        else collectorPaused_=false;
        // A new instance must pass PID and RSS checks before ordinary work
        // resumes, even when the previous 20-second check is still fresh.
        watch_.reset(work);
        return watch_.check(collector_.pid(),schedule_.pid(),end) && healthy();
    }
    Json identities() const {
        Json ids;
        collector_.identify(ids);
        schedule_.identify(ids);
        return ids;
    }
    bool watch(Millis duration) {
        const auto end=Clock::now()+duration;
        while(!stopRequested && healthy()) {
            if(Clock::now()>=end) return true;
            // Observe disconnects without consuming control messages.
            pollfd exits[]{collector_.exitEvent(),schedule_.exitEvent()};
            auto remaining=std::chrono::ceil<Millis>(end-Clock::now()).count();
            if(remaining<=0)continue;
            int n=::poll(exits,2,static_cast<int>(std::min<int64_t>(remaining,500)));
            if(n>0 || (n<0 && errno!=EINTR))return false;
        }
        return false;
    }
    bool start(const fs::path& release,const fs::path& work,const std::string& version,bool paused) {
        const auto end=Clock::now()+timeout_;
        schedulePaused_=paused;
        collectorPaused_=false;
        schedule_.launch(release,work,version,paused);
        if (!schedule_.ready(end)) return false;
        collector_.launch(release,work,version,false);
        if (!collector_.ready(end)) return false;
        watch_.reset(work);
        return watch_.check(collector_.pid(),schedule_.pid(),end) && healthy();
    }
    bool prepareMaintenance(Millis timeout,bool pauseCollector) {
        const auto end=Clock::now()+timeout;
        schedulePaused_=true;
        if(!schedule_.pause(end)) return false;
        if(!pauseCollector)return healthy();
        collectorPaused_=true;
        return collector_.pause(end) && healthy();
    }
    bool prepareSwitch(Millis timeout) {return prepareMaintenance(timeout,true);}
    bool resumePaused() {
        const auto end=Clock::now()+timeout_;
        if (collectorPaused_ && !collector_.resume(end)) return false;
        collectorPaused_=false;
        if (schedulePaused_ && !schedule_.resume(end)) return false;
        schedulePaused_=false;
        return true;
    }
    bool resume() { return resumePaused() && healthy(); }
    // A paused worker can become ready yet fail as soon as it starts work.
    // Start the observation period only after RESUME has been acknowledged.
    bool resumeAndObserve(Millis duration) {
        return resume() && watch(duration);
    }
    bool stop(bool requireClean=false) {
        // Send a normal STOP and keep the socket open until the peer exits.
        // A failed candidate may have already exited nonzero before rollback.
        schedule_.requestExit();
        collector_.requestExit();
        const auto end=Clock::now()+timeout_;
        while (schedule_.alive() || collector_.alive()) {
            if (Clock::now()>=end) return false;
            ::poll(nullptr,0,30);
        }
        return !requireClean || (schedule_.clean() && collector_.clean());
    }
};
} // namespace bdw_update
