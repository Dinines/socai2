// Foreground, opt-in release manager. No inbound listener, command input or service installation.
#include "managed_children.h"
#include "scheduled_restart.h"
#include "report_update.h"
#include "unpack.h"
#include <deque>
#include <fstream>
#include <iostream>
#include <regex>
#include <sys/file.h>

namespace bdw_update {
using detail::require;

void checkPrivate(const fs::path& file, bool directory=true) {
    struct stat s{};
    require(::lstat(file.c_str(),&s)==0 && (directory? S_ISDIR(s.st_mode):S_ISREG(s.st_mode)) &&
        s.st_uid==::geteuid() && (s.st_mode&077)==0);
}
void syncDirectory(const fs::path& dir) {
    int d=::open(dir.c_str(),O_DIRECTORY|O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    require(d>=0);
    const auto result=::fsync(d);
    ::close(d);
    require(result==0);
}
Json readPrivate(const fs::path& file) {
    checkPrivate(file,false);
    require(fs::file_size(file)<=65536);
    std::ifstream input(file);
    return Json::parse(input);
}
void store(const fs::path& path,const Json& state) {
    const auto temp=path.string()+"."+newIdentity();
    const auto bytes=state.dump();
    int fd=::open(temp.c_str(),O_CREAT|O_EXCL|O_WRONLY|O_CLOEXEC,0600);
    require(fd>=0);
    const bool ok=::write(fd,bytes.data(),bytes.size())==static_cast<ssize_t>(bytes.size()) &&
                  ::fsync(fd)==0;
    if (::close(fd)!=0 || !ok || ::rename(temp.c_str(),path.c_str())!=0) {
        ::unlink(temp.c_str());
        throw std::runtime_error("persist");
    }
    syncDirectory(path.parent_path());
}
Key secret(const std::string& value) {
    detail::checkHex(value,32);
    const auto bytes=detail::decodeHex(value);
    Key key;
    std::copy(bytes.begin(),bytes.end(),key.begin());
    return key;
}
int number(const Json& cfg,const char* field,int high) {
    const auto n=detail::unsignedNumber(cfg.at(field));
    require(n>0 && n<=static_cast<unsigned>(high));
    return static_cast<int>(n);
}
std::array<int,4> rank(const std::string& value) {
    static const std::regex version(R"(^[ce]bpf([0-9]{1,6})\.([0-9]{1,6})(?:\.([0-9]{1,6}))?(?:-rc\.([0-9]{1,6}))?$)");
    std::smatch parts;
    require(std::regex_match(value,parts,version));
    return {std::stoi(parts[1]),std::stoi(parts[2]),parts[3].matched?std::stoi(parts[3]):0,
            parts[4].matched?std::stoi(parts[4]):1000000};
}
struct Release {
    fs::path dir;
    std::string version;
    std::string id;
    Json components;
};
// A first install can supervise its local children without any update credentials,
// transport, or journal recovery. Both modes validate the same private layout.
class LocalManager {
protected:
    const fs::path root_,work_,state_;
    const std::string agent_;
    const Millis observe_;
    Group group_;
    ScheduledRestart schedule_;
    std::string server_;
    Millis ready_;
    size_t limit_=0;
    std::chrono::seconds delay_{0},window_{0};
    std::deque<Clock::time_point> attempts_;
    bool exhausted_=false;

    Release checkRelease(const std::string& id) const {
        if(id!="base") detail::checkUuid(id);
        const auto dir=root_/"releases"/id;
        const auto manifest=readPrivate(root_/"releases"/(id+".json"));
        const auto version=manifest.at("version").get<std::string>();
        rank(version);
        require(version.substr(0,4)==std::string(CLIENT_VERSION).substr(0,4));
        const auto& components=manifest.at("components");
        require(verifyReleaseSet(manifest,id=="base"));
        for(auto& part:components.items()) require(fileSha256(dir/part.key())==part.value());
        return {dir,version,id,components};
    }
    Release current() const {
        const auto dest=fs::read_symlink(root_/"current");
        require(dest.parent_path()=="releases");
        return checkRelease(dest.filename());
    }
    bool startChecked(const Release& release,bool paused) {
        try {
            return group_.start(release.dir,work_,release.version,paused) && group_.watch(observe_);
        } catch (const std::exception&) {return false;}
    }
    int stop() {
        const bool stopped=group_.stop(true);
        // The system service must not start a second retry window.
        if(exhausted_)return 2;
        return stopRequested && stopped ? 0 : 1;
    }
    bool sessionActive(const Release& old) const {
        // Only verified worker-only releases omit the optional component.
        // A missing file in a legacy release must still stop the switch.
        if(!old.components.contains("bdw_shell"))return false;
        struct stat shell{};
        require(::stat((old.dir/"bdw_shell").c_str(),&shell)==0);
        for (auto& p : fs::directory_iterator("/proc")) {
            const auto name=p.path().filename().string();
            if(name.find_first_not_of("0123456789")!=std::string::npos) continue;
            struct stat s{};
            if (::stat((p.path()/"exe").c_str(),&s)==0 &&
                s.st_dev==shell.st_dev && s.st_ino==shell.st_ino) return true;
        }
        return false;
    }
    // Before a voluntary restart, refuse to disturb a working installation
    // when the configured service cannot even answer its read-only probe.
    bool siteAvailable() const {
        try {
            if(server_.compare(0,7,"http://")!=0)return false;
            httplib::Client client(server_);
            client.set_connection_timeout(ready_);
            client.set_read_timeout(ready_);
            client.set_write_timeout(ready_);
            client.set_max_timeout(ready_);
            client.set_follow_location(false);
            client.set_decompress(false);
            std::string body;
            auto result=client.Get("/AgentPing",[&](const char* bytes,size_t size) {
                if(size>8-body.size())return false;
                body.append(bytes,size);
                return true;
            });
            return result && result->status==200 && body=="BDW_PONG";
        } catch(const std::exception&) {return false;}
    }
    bool planned(const Release& active) {
        const auto role=schedule_.due();
        if(role==RestartRole::None)return true;
        auto defer=[&](){
            schedule_.defer(role);
            std::cerr<<"SCHEDULE_DEFERRED\n";
            return true;
        };
        if(!siteAvailable())return defer();
        const auto selected=current();
        if(selected.id!=active.id || selected.version!=active.version ||
           selected.components!=active.components)return defer();
        const bool collector=role==RestartRole::Collector;
        const auto fault=collector?Fault::Collector:Fault::Schedule;
        // Keep live collection running while replacing S. When replacing C,
        // hold S's intake only until the new collector is ready.
        if(!group_.prepareMaintenance(schedule_.drain(),collector) || sessionActive(active)) {
            if(stopRequested || !group_.resume())return false;
            return defer();
        }
        if(stopRequested)return false;
        bool ready=false;
        try {
            ready=group_.stopOne(fault,true) && group_.startOne(fault,active.dir,work_,active.version);
        } catch(const std::exception&) { ready=false; }
        if(!ready) {
            // A failed replacement must not take down the healthy peer.
            // Never launch over an unreaped PID or with a paused scheduler.
            if(stopRequested || !group_.stopOne(fault) || !group_.resumePaused())return false;
            defer();
            return recoverIdle(active);
        }
        // The replacement already passed its READY and PID/RSS tests.
        // If its peer exits during observation, retain this role's new clock.
        schedule_.succeeded(role);
        if(!group_.resumeAndObserve(observe_))return recoverIdle(active);
        std::cerr<<(collector?"SCHEDULED_CLIENT\n":"SCHEDULED_SCH\n");
        return true;
    }
    // Ordinary supervision only. Never repair individual processes while
    // validating a candidate release or waiting for a switch receipt.
    bool recoverIdle(const Release& active) {
        if(stopRequested || !limit_)return false;
        const auto role=group_.idleFault();
        if(role!=Fault::Schedule && role!=Fault::Collector)return false;
        while(!stopRequested) {
            if(!group_.stopOne(role))return false;
            const auto now=Clock::now();
            while(!attempts_.empty() && now-attempts_.front()>=window_)attempts_.pop_front();
            if(attempts_.size()>=limit_) {
                exhausted_=true;
                std::cerr<<"RECOVERY_LIMIT\n";
                return false;
            }
            std::cerr<<"LOCAL_RECOVERY_WAIT\n";
            while(!stopRequested && Clock::now()<now+delay_)::poll(nullptr,0,50);
            if(stopRequested || group_.idleFault()!=role)return false;
            attempts_.push_back(Clock::now());
            // Recheck both image digests and the version pointer. Reloading
            // only the failed role must never introduce a mixed version.
            const auto checked=current();
            if(checked.id!=active.id || checked.version!=active.version ||
               checked.components!=active.components)return false;
            if(group_.startOne(role,active.dir,work_,active.version) && group_.watch(observe_)) {
                schedule_.restarted(role==Fault::Schedule ? RestartRole::Schedule : RestartRole::Collector);
                std::cerr<<(role==Fault::Schedule ? "RECOVERED_SCH\n" : "RECOVERED_CLIENT\n");
                return true;
            }
        }
        return false;
    }
public:
    LocalManager(const fs::path& root,const Json& cfg)
      :root_(root),work_(root/"work"),state_(root/"progress.json"),
       agent_(cfg.at("agent_guid").get<std::string>()),
       observe_(number(cfg,"observe_ms",600000)),group_(Millis(number(cfg,"ready_ms",600000))),
       schedule_(cfg,agent_),ready_(number(cfg,"ready_ms",600000)) {
        detail::checkId(agent_,100);
        for(auto sub:{"work","staging","releases"}) checkPrivate(root/sub);
        require(fs::read_symlink(work_/"bdw_shell")=="../current/bdw_shell");
        const auto client=readPrivate(work_/"client-config.json");
        if(schedule_.enabled())server_=client.at("server_addr").get<std::string>();
        require(client.at("agent_guid")==agent_ && client.at("deploy_mode")!="nohup");
        if(cfg.contains("recovery")) {
            using Seconds=std::chrono::seconds;
            const auto& opt=cfg.at("recovery");
            require(opt.is_object() && opt.size()==3);
            delay_=Seconds(number(opt,"delay_seconds",300));
            window_=Seconds(number(opt,"window_seconds",86400));
            require(window_>=Seconds(10) && delay_<window_);
            limit_=number(opt,"limit",10);
        }
    }
    int supervise() {
        require(fs::symlink_status(state_).type()==fs::file_type::not_found);
        const auto active=current();
        if(!startChecked(active,false)) {
            if(!group_.stop(false)) return 1;
            return stopRequested ? 0 : 2;
        }
        schedule_.reset();
        std::cerr<<"LOCAL_READY\n";
        while(!stopRequested) {
            if(group_.watch(schedule_.waitFor(observe_))) {
                if(schedule_.due()==RestartRole::None)continue;
                if(fs::symlink_status(state_).type()!=fs::file_type::not_found || !planned(active))break;
                continue;
            }
            if(stopRequested || fs::symlink_status(state_).type()!=fs::file_type::not_found ||
               !recoverIdle(active))break;
            std::cerr<<"LOCAL_READY\n";
        }
        return stop();
    }
};
class Manager : private LocalManager {
    const Key key_;
    StageConfig stage_;
    Millis period_,drain_;
    httplib::Client http_;
    Json journal_;
    std::string id_;
    int seq_=0;
    int protocol_=1;

    bool canRepair() const {
        if(journal_.is_null())return true;
        if(journal_.contains("pending"))return false;
        if(journal_.contains("blocked"))return true; // local work only
        const auto& phase=journal_.at("phase");
        return phase=="failed" || phase=="succeeded" || phase=="rolled_back";
    }

    void activateRelease(const Release& release) const {
        const auto tmp=root_/(".next-"+newIdentity());
        fs::create_symlink(fs::path("releases")/release.id,tmp);
        fs::rename(tmp,root_/"current");
        syncDirectory(root_);
    }
    void save() { store(state_,journal_); }
    bool resumedDuringSwitch_=false;

    bool ack(bool recovering=false) {
        // A transport retry reuses the original business evidence, even after a lost final reply.
        const auto& pending=journal_.at("pending");
        while(!stopRequested) {
            int status=0;
            try {status=reportUpdate(http_,key_,id_,pending);}
            catch(const std::exception&) {
                std::cerr<<"RETRY_REPORT\n";
                // A failed trial confirmation must not park the new scheduler
                // in PAUSED. Restore locally before replaying this exact receipt.
                if(!recovering && pending.at("stage")=="confirming")return false;
                // The server may already have stored this sequence. Resume work
                // while waiting, then ask for a fresh drain before any stop.
                if(!recovering && !resumedDuringSwitch_ && pending.at("stage")=="switching") {
                    require(group_.resume());
                    resumedDuringSwitch_=true;
                }
                if(pending.at("stage")=="rollback_failed")
                    ::poll(nullptr,0,static_cast<int>(period_.count()));
                else if(!group_.watch(period_)) {
                    // The pending payload is immutable. A repaired process
                    // gets a new identity for future work, never for this ACK.
                    require(!stopRequested && recoverIdle(current()));
                }
                continue;
            }
            if(status==409) {
                // Authenticated, definitive rejection. Never replay the rejected
                // observation or promote it to the last accepted phase.
                journal_["rejected"]=pending;
                if(pending.at("stage")=="failed" || pending.at("stage")=="rolled_back")
                    journal_["blocked"]=true;
                journal_.erase("pending");
                save();
                return false;
            }
            require(status==200);
            seq_=pending.at("seq");
            journal_["seq"]=seq_;
            journal_["phase"]=pending.at("stage");
            journal_.erase("pending");
            save();
            return true;
        }
        throw std::runtime_error("stopping");
    }
    bool report(const std::string& stage,const std::string& version,const std::string& error="") {
        require(!journal_.contains("pending"));
        Json components=Json::array();
        if(stage!="rollback_failed") {
            if (!group_.healthy()) return false;
            // A pre-switch failure closes the original claim. Its identities
            // are the ones observed at claim time, even across a manager exit.
            const auto ids=stage=="failed" ? journal_.at("old_instances") : group_.identities();
            for(const auto& item:ids.items())
                components.push_back({{"name",item.key()},{"instance_id",item.value()},
                                      {"build_id",version},{"ready",true}});
        }
        journal_["pending"]={{"seq",seq_+1},{"stage",stage},{"package_id",journal_.at("task").at("package_id")},
            {"agent_guid",agent_},{"running_version",version},{"components",components},{"error_code",error}};
        save();
        return ack();
    }
    Release restore(const std::string& oldId) {
        bool ready=false;
        Release old;
        if(stopRequested) throw std::runtime_error("stopping");
        try {
            require(group_.stop());
            old=checkRelease(oldId);
            activateRelease(old);
            ready=startChecked(old,true) && group_.resumeAndObserve(observe_);
        } catch(const std::exception&) { ready=false; }
        if(!ready) {
            group_.stop();
            // Cancellation during READY or observation is not evidence of a
            // broken release. Leave the last accepted phase for recovery.
            if(stopRequested) throw std::runtime_error("stopping");
            if(!journal_.contains("pending"))report("rollback_failed","","restore_failed");
            throw std::runtime_error("restore");
        }
        if(journal_.contains("pending")) {
            require(journal_.at("pending").at("stage")=="confirming");
            ack(true);
            report("rolled_back",old.version,"confirmation_unavailable");
        } else report("rolled_back",old.version,"start_failed");
        return old;
    }
    Release install(const Release& old,const Json& task) {
        id_=task.at("task_id").get<std::string>();
        seq_=0;
        journal_={{"task",task},{"previous",old.id},{"old_instances",group_.identities()},
                  {"seq",0},{"phase","claimed"}};
        save();
        const char* phase="package_request";
        uint64_t until=0;
        Release target;
        const auto archive=fs::path(stage_.directory)/(id_+".tar");
        bool staged=false;
        try {
            const auto version=task.at("target_version").get<std::string>();
            require(version.substr(0,4)==old.version.substr(0,4) && rank(version)>rank(old.version));
            const auto bundle=stagePackage(http_,key_,task,stage_,phase,old.version);
            phase="package_contents";
            staged=true;
            require(protocol_==2 || !bundle.manifest.contains("bundle_format"));
            const auto bytes=detail::unsignedNumber(bundle.manifest.at("size"));
            const auto available=fs::space(root_/"releases").available;
            require(available>=bytes && available-bytes>=stage_.reserveBytes);
            const auto dest=root_/"releases"/id_;
            unpackRelease(archive,dest,bundle);
            require(fs::space(dest).available>=stage_.reserveBytes);
            store(root_/"releases"/(id_+".json"),bundle.manifest);
            target=checkRelease(id_);
            require(target.version==version);
            until=bundle.until;
            fs::remove(archive);
        } catch(const std::exception&) {
            if(staged) {
                std::error_code ec;
                fs::remove(archive,ec);
            }
            report("failed",old.version,phase);
            return old;
        }
        if(!report("verified",old.version)) {
            report("failed",old.version,"release_rejected");
            return old;
        }
        if (group_.identities()!=journal_.at("old_instances")) {
            report("failed",old.version,"interrupted");
            return old;
        }
        if (!group_.prepareSwitch(drain_) || sessionActive(old) || detail::unixSeconds()>=until) {
            if(stopRequested) throw std::runtime_error("stopping");
            require(group_.resume());
            report("failed",old.version,"maintenance_busy");
            return old;
        }
        resumedDuringSwitch_=false;
        if(!report("switching",old.version)) {
            require(group_.resume());
            report("failed",old.version,"release_rejected");
            return old;
        }
        // After a lost reply the old version could have accepted additional
        // work. Re-establish exclusive access. No forced stop of a busy worker.
        if(resumedDuringSwitch_) {
            while(!stopRequested && detail::unixSeconds()<until) {
                if(group_.prepareSwitch(drain_) && !sessionActive(old)) break;
                require(group_.resume() && group_.watch(period_));
            }
        }
        if(stopRequested) throw std::runtime_error("stopping");
        if(detail::unixSeconds()>=until) {
            require(group_.resume());
            report("failed",old.version,"expired_before_stop");
            return old;
        }
        bool ready=false;
        try {
            require(group_.stop(true));
            require(detail::unixSeconds()<until);
            activateRelease(target);
            ready=startChecked(target,true);
        } catch(const std::exception&) {ready=false;}
        if(!ready) return restore(old.id);
        if(!report("confirming",target.version) || !group_.resumeAndObserve(observe_) ||
           !report("succeeded",target.version)) return restore(old.id);
        return target;
    }
    void closeInterrupted(const Release& active) {
        if(journal_.is_null() || journal_.contains("blocked"))return;
        const auto& phase=journal_.at("phase");
        if(phase=="claimed" || phase=="verified") {
            require(active.id==journal_.at("previous") &&
                    active.version==journal_.at("task").at("from_version"));
            report("failed",active.version,"interrupted");
        }
    }
    Release recover() {
        if (fs::exists(state_)) {
            journal_=readPrivate(state_);
            require(journal_.at("task").at("agent_guid")==agent_);
            id_=journal_.at("task").at("task_id").get<std::string>();
            seq_=journal_.at("seq");
            if (journal_.contains("pending")) {
                const auto stage=journal_.at("pending").at("stage").get<std::string>();
                // Keep the last known usable version online while a durable
                // receipt is retried. Never activate a package during replay.
                if (stage=="switching" || stage=="confirming") {
                    const auto previous=checkRelease(journal_.at("previous").get<std::string>());
                    activateRelease(previous);
                    require(startChecked(previous,false));
                    if(ack(true) || journal_.at("phase")=="switching")
                        report("rolled_back",previous.version,"interrupted");
                    else closeInterrupted(previous);
                    return previous;
                }
                if(stage!="rollback_failed") {
                    const auto active=current();
                    require(startChecked(active,false));
                    if(!ack(true) && stage=="succeeded")
                        return restore(journal_.at("previous").get<std::string>());
                    closeInterrupted(active);
                    return active;
                }
                ack(true);
            }
            const auto& phase=journal_.at("phase");
            if(!journal_.contains("blocked") && (phase=="switching" || phase=="confirming"))
                return restore(journal_.at("previous").get<std::string>());
            require(phase!="rollback_failed");
        }
        const auto active=current();
        require(startChecked(active,false));
        closeInterrupted(active);
        return active;
    }
public:
    Manager(const fs::path& root, const Json& cfg)
      :LocalManager(root,cfg),key_(secret(cfg.at("agent_key"))),
       stage_{(root/"staging").string(),secret(cfg.at("publisher_hex")),
              detail::unsignedNumber(cfg.at("max_bytes")),detail::unsignedNumber(cfg.at("reserve_bytes"))},
       period_(number(cfg,"poll_ms",3600000)),drain_(number(cfg,"drain_ms",3600000)),
       http_(cfg.at("host").get<std::string>(),number(cfg,"port",65535)) {
        require(cfg.at("enabled")==true);
        if(cfg.contains("bundle_protocol"))protocol_=number(cfg,"bundle_protocol",2);
        const auto timeout=Millis(number(cfg,"http_timeout_ms",600000));
        http_.set_connection_timeout(timeout);
        http_.set_read_timeout(timeout);
        http_.set_write_timeout(timeout);
        http_.set_max_timeout(timeout);
    }
    int run() {
        try {
            auto active=recover();
            schedule_.reset();
            while(!stopRequested) {
                if(!group_.healthy()) {
                    if(!canRepair() || !recoverIdle(active))break;
                    continue;
                }
                std::optional<Json> task;
                try {
                    if(!journal_.contains("blocked"))
                        task=pollUpdate(http_,key_,agent_,group_.identities(),std::nullopt,active.version,protocol_).task;
                }
                catch(const std::exception&) {std::cerr<<"POLL_UNAVAILABLE\n";}
                if(task && !stopRequested) {
                    auto previous=group_.identities();
                    active=install(active,*task);
                    const auto after=group_.identities();
                    if(previous.at("bdw_sch")!=after.at("bdw_sch") &&
                       previous.at("bdw_client")!=after.at("bdw_client"))schedule_.reset();
                } else if(!stopRequested && canRepair() && !planned(active))break;
                if(!group_.watch(canRepair()?schedule_.waitFor(period_):period_) &&
                   (!canRepair() || !recoverIdle(active)))break;
            }
        } catch(const std::exception&) {
            std::cerr<<"MAINTENANCE_STOPPED\n";
        }
        return stop();
    }
};
} // namespace bdw_update

int main(int argc,char** argv) {
    using namespace bdw_update;
    if(argc!=2) return 2;
    ::umask(0077);
    std::signal(SIGTERM,requestStop);
    std::signal(SIGINT,requestStop);
    std::signal(SIGPIPE,SIG_IGN);
    try {
        const fs::path root=fs::canonical(argv[1]);
        checkPrivate(root);
        const int lease=::open((root/"maintenance.lock").c_str(),O_RDWR|O_CREAT|O_CLOEXEC|O_NOFOLLOW,0600);
        require(lease>=0 && ::flock(lease,LOCK_EX|LOCK_NB)==0);
        const auto cfg=readPrivate(root/"maintenance.json");
        if(cfg.at("enabled")==false) {
            require(cfg.size()==4u+cfg.count("recovery")+cfg.count("scheduled_restart"));
            return LocalManager(root,cfg).supervise();
        }
        Manager manager(root,cfg);
        return manager.run();
    } catch(const std::exception&) {
        std::cerr<<"MANAGER_UNAVAILABLE\n";
        return 2;
    }
}
