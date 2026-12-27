#pragma once
#include "settings.hpp"
#include "lifecycle.hpp"

namespace bdw_install {
struct Active {
    std::string name="base",build=version,phase="initial";
    std::map<string,string> files;
    bool unresolved=false;
};

inline bool digest(const string& s) {
    return s.size()==64 && s.find_first_not_of("0123456789abcdefABCDEF")==string::npos;
}

inline void managerSettings(const J& m) {
    if(m.contains("recovery"))recovery(m.at("recovery"));
    if(m.contains("scheduled_restart"))scheduledRestart(m.at("scheduled_restart"));
    if(m.at("enabled")==false) {
        check(m.size()==4u+m.contains("recovery")+m.contains("scheduled_restart"),
              "unexpected local manager fields");
        return;
    }
    check(!m.contains("bundle_protocol") || number(m.at("bundle_protocol"),1,2),
          "invalid bundle_protocol");
    check(m.at("enabled")==true && digest(text(m,"agent_key")) && digest(text(m,"publisher_hex")) &&
          word(text(m,"host"),".-",253) && number(m.at("port"),1,65535) &&
          number(m.at("poll_ms"),1,3600000) && number(m.at("drain_ms"),1,3600000) &&
          number(m.at("http_timeout_ms"),1,600000) &&
          m.at("max_bytes").is_number_unsigned() && m.at("max_bytes")>0 &&
          m.at("reserve_bytes").is_number_unsigned(),"invalid update settings");
}

// Only the manager validates publisher signatures at download time. After the
// switch it retains the private manifest and journal, not the signed archive.
// Never probe candidate binaries by executing them during a maintenance check.
inline string inspectPrograms(const Path& p,Active& a) {
    string installedPackage;
    if(a.name!="base") {
        const auto dir=p/"releases"/a.name;
        own(dir,0700);
        const auto info=object(p/"releases"/(a.name+".json"),true);
        installedPackage=text(info,"package_id");
        a.build=text(info,"version");
        const bool workers=info.contains("bundle_format");
        check((workers?(info.at("bundle_format")=="workers-v2" && info.size()==9):info.size()==8) &&
              info.at("platform")=="linux" && info.at("arch")=="x86_64" &&
              info.at("size").is_number_unsigned() && info.at("size")>0 &&
              info.at("expires_at").is_number_unsigned() && digest(text(info,"sha256")) &&
              word(installedPackage,"._-",64) && newer(a.build,version),"unexpected release manifest");
        const auto& entries=info.at("components");
        check(entries.is_object(),"invalid component list");
        std::set<string> names;
        for(auto& item:entries.items())names.insert(item.key());
        check(releaseFiles(names,workers),"unexpected release components");
        if(!names.count("bdw_shell"))
            check(!present(dir/"bdw_shell"),"unlisted release component");
        for(auto& name:names) {
            auto hash=text(entries,name);
            check(digest(hash),"invalid component digest");
            a.files.emplace(name,hash);
        }
    }
    for(auto& item:a.files)checkProgram(p/"releases"/a.name/item.first,item.second);
    return installedPackage;
}

inline Active activeRelease(const Path& p,const J& id,Access access,bool updates) {
    Active a;
    auto link=fs::read_symlink(p/"current");
    a.name=link.filename().string();
    check((a.name=="base" || taskId(a.name)) && link.string()=="releases/"+a.name,
          "unexpected current release link");
    if(!present(p/"progress.json")) {
        check(a.name=="base","missing release journal");
        return a;
    }
    const auto journal=object(p/"progress.json",true);
    const auto& task=journal.at("task");
    check(task.is_object() && task.size()==6 && task.at("agent_guid")==id.at("agent_guid") &&
          task.at("state")=="claimed","update identity mismatch");
    const Progress state{text(journal,"phase"),text(task,"task_id"),text(journal,"previous"),
                         text(task,"from_version"),text(task,"target_version"),text(task,"package_id"),
                         journal.contains("pending")};
    const auto& seq=journal.at("seq");
    check(seq.is_number_unsigned() && (state.phase=="claimed" ? seq==0 : seq>0) &&
          word(state.package,"._-",64),"invalid update record");
    a.phase=state.phase;
    a.unresolved=!state.settled();
    if(!a.unresolved) {
        const auto pkg=inspectPrograms(p,a);
        check(state.matches(a.name,a.build,pkg),"update journal and current release disagree");
        return a;
    }
    string stage,reason;
    if(state.pending) {
        const auto& receipt=journal.at("pending");
        check(receipt.at("agent_guid")==id.at("agent_guid") && receipt.at("package_id")==state.package &&
              receipt.at("seq").is_number_unsigned() && seq<2147483647 &&
              receipt.at("seq")==seq.get<unsigned>()+1,"invalid pending receipt");
        stage=text(receipt,"stage");
        if(stage=="failed" && state.phase=="switching") {
            reason=text(receipt,"error_code");
            check(receipt.at("running_version")==state.from,"invalid pre-stop version");
        }
    }
    check(state.allowsOpen(access,updates,stage,reason),"update or receipt unresolved, keep installation for recovery");
    const auto pkg=inspectPrograms(p,a);
    check(state.openMatches(a.name,a.build,pkg,stage),"update journal and current release disagree");
    if(access==Access::Recover && a.name!=state.previous) {
        // Manager::recover may return to the previous release. Verify that
        // target as well before starting the installed manager.
        Active prior;
        prior.name=state.previous;
        inspectPrograms(p,prior);
        check(prior.build==state.from,"invalid previous version");
    }
    return a;
}

// The manager lease covers normal supervision. A surviving orphan can still
// hold an executable after a manager crash, so refuse removal in that case.
inline bool managerBusy(const Path& root) {
    auto path=root/"maintenance.lock";
    if(!present(path))return false;
    own(path,0600);
    File lock(::open(path.c_str(),O_RDONLY|O_CLOEXEC|O_NOFOLLOW));
    if(!::flock(lock.fd,LOCK_SH|LOCK_NB))return false;
    check(errno==EWOULDBLOCK,"cannot check manager lease");
    return true;
}
inline void requireStopped(const Path& root) {
    const string prefix=(root/"releases").string()+"/";
    for(const auto& proc:fs::directory_iterator("/proc")) {
        const string pid=proc.path().filename().string();
        if(pid.find_first_not_of("0123456789")!=string::npos)continue;
        std::error_code ec;
        const auto exe=fs::read_symlink(proc.path()/"exe",ec).string();
        if(ec) {
            if(ec==std::errc::no_such_file_or_directory)continue;
            struct stat st{};
            if(::stat(proc.path().c_str(),&st)==0 && st.st_uid!=::geteuid())continue;
            check(false,"cannot check for surviving processes");
        }
        check(exe.rfind(prefix,0)!=0 && exe!=(root/"bdw_maintenance").string(),
              "client processes still running, stop first");
    }
}

// Only run the build-time service functions. No installed script, user input
// or shell environment can provide a command or override systemctl.
inline void service(const Path& root,const string& op) {
    check(op=="start" || op=="stop" || op=="detach","invalid service operation");
    const string script=string("set -eu -o pipefail\nfail() { echo \"$*\" >&2; exit 1; }\n"
                               "root=$1\nunit=$2\n")+serviceHelpers+"\nservice_"+op+"\n";
    const auto child=::fork();
    check(child>=0,"cannot invoke service manager");
    if(!child) {
        const char* env[]={"PATH=/usr/sbin:/usr/bin:/sbin:/bin","LC_ALL=C",nullptr};
        ::execle("/bin/bash","bash","--noprofile","--norc","-c",script.c_str(),"bdwctl",
                 root.c_str(),unitName,static_cast<char*>(nullptr),env);
        ::_exit(126);
    }
    int status=0;
    pid_t result;
    do {result=::waitpid(child,&status,0);}while(result<0 && errno==EINTR);
    check(result==child && WIFEXITED(status) && WEXITSTATUS(status)==0,"service operation failed");
}
} // namespace bdw_install
