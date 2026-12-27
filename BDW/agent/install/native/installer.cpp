#include "settings.hpp"
#include "account.hpp"
#include "installed.hpp"
#include <ifaddrs.h>
#include <memory>

namespace bdw_install {
using Checks=std::map<string,string>;
const std::array<string,3> parts={"bdw_client","bdw_sch","bdw_shell"};
const std::array<string,5> tools={"bdw_client","bdw_sch","bdw_shell","bdw_maintenance","bdw_preflight"};
const std::array<string,8> folders={"releases","releases/base","staging","work","work/logs","work/probe","work/modules","work/rc"};
const string managerName="bdw_maintenance",probe="bdw_preflight";

Checks manifest(const Path& p,bool bundle) {
    std::istringstream in(small(p));
    Checks found;
    string row;
    while(std::getline(in,row)) {
        check(row.size()>66 && row[64]==' ' && (row[65]==' ' || row[65]=='*'),"invalid SHA256SUMS");
        auto name=row.substr(66), h=row.substr(0,64);
        check(h.find_first_not_of("0123456789ABCDEFabcdef")==string::npos &&
              std::find(tools.begin(),tools.end(),name)!=tools.end() && (bundle || name!=probe),
              "unexpected checksum entry");
        for(char& c:h) if(c>='A' && c<='F') c+=32;
        check(found.emplace(name,h).second,"duplicate checksum");
    }
    check(found.size()==tools.size()-(bundle?0:1),"incomplete SHA256SUMS");
    return found;
}
Path target(const Path& p,const string& name) {
    return (name==managerName || name==probe?p:p/"releases/base")/name;
}
#ifndef BDW_MONITOR_ONLY
#define BDW_MONITOR_ONLY 0
#endif
constexpr bool monitorOnly=BDW_MONITOR_ONLY;
mode_t componentMode(const string& name,bool isolated) {
    return (monitorOnly || isolated) && name=="bdw_shell" ? 0400 : 0500;
}
J baseManifest(const Checks& sums) {
    J entries=J::object();
    for(const auto& n:parts)entries[n]=sums.at(n);
    return J{{"version",version},{"components",entries}};
}
// Only run a verified packaged component in version or preflight mode.
enum class Check { Version, Network, CommandSource };
string runCheck(const Path& exe,const Path& wd,Check kind) {
    const bool network=kind==Check::Network;
    int pipes[2];check(!::pipe2(pipes,O_CLOEXEC),"pipe failed");
    File reader(pipes[0]),writer(pipes[1]);
    const auto pid=::fork();
    check(pid>=0,"fork failed");
    if(!pid) {
        int nil=::open("/dev/null",O_RDWR);
        if(nil<0 || ::chdir(wd.c_str()) || ::dup2(nil,0)<0 || ::dup2(nil,2)<0 || ::dup2(writer.fd,1)<0) ::_exit(125);
        ::close(nil);
        ::alarm(kind==Check::Version?10:15);
        const char* option=kind==Check::CommandSource?"--probe-command-source":"--version";
        const char* args[]={exe.c_str(),network?nullptr:option,nullptr};
        char* env[]={nullptr};
        ::execve(exe.c_str(),const_cast<char**>(args),env);
        ::_exit(126);
    }
    ::close(writer.fd);writer.fd=-1;
    char buf[256]{};
    string out;
    for(;;) {
        auto n=::read(reader.fd,buf,sizeof(buf));
        if(n<0 && errno==EINTR)continue;
        check(n>=0,"cannot read component validation result");
        if(!n)break;
        if(out.size()<=256)out.append(buf,size_t(n));
    }
    int status=0;pid_t result;
    do {result=::waitpid(pid,&status,0);}while(result<0 && errno==EINTR);
    check(result==pid && WIFEXITED(status),"program timed out or stopped unexpectedly");
    const int rc=WEXITSTATUS(status);
    if(network) {
        check(rc!=2,"cannot open capture socket, check NET_RAW");
        check(rc!=3,"no packet filter available");
    }
    check(rc==0,"component validation failed");
    return out;
}
struct NetworkCheck {
    string summary;
    bool classic;
};
NetworkCheck capability(const Path& p,bool enabled) {
    if(!enabled)return {"NETWORK_CHECK=deferred",false};
    string result=runCheck(p/probe,p,Check::Network);
    for(const string kind:{"classic","ebpf"}) {
        if(result==kind+"\n" || result==kind+"+owner\n")
            return {"NETWORK_CHECK="+kind+" OWNER_CHECK="+(result==kind+"\n"?"unavailable":"available"),
                    kind=="classic"};
    }
    throw Invalid("unexpected preflight result");
}
string installedSource(const Path& p,const J& id) {
    const auto file=p/"work/command-source";
    if(!id.contains("command_source")) {
        check(!present(file),"unexpected command source for legacy installation");
        return "history";
    }
    own(file,0400);
    const auto source=text(id,"command_source");
    check((source=="ebpf" || source=="history") && small(file,8)==source+"\n",
          "invalid installed command source");
    return source;
}

void guard(const Path& root) {
    check(!present(root),"installation exists, refusing replacement");
    const auto checkExisting=[](const string& name) {
        for(auto base:{"/etc/systemd/system","/run/systemd/system","/usr/local/lib/systemd/system","/usr/lib/systemd/system","/lib/systemd/system"}) {
            auto unit=Path(base)/(name+".service");
            check(!present(unit) && !present(unit.string()+".d"),"existing service unit");
        }
        for(auto p:{Path("/run")/(name+".pid"),Path("/var/run")/(name+".pid"),Path("/etc/init.d")/name,Path("/opt/bdw")/name})
            check(!present(p),"existing BDW task or installation");
    };
    for(const auto& name:tools)if(name!=probe)checkExisting(name);
    // Previous installations may still have a separate supervisor.
    checkExisting("bdw_daemon");
    check(!present("/opt/bdw/client-config.json"),"existing BDW configuration");
}

struct Installation {
    J id;
    Checks base;
    Active active;
    string source;
};
Installation verify(const Path& p,const Path& root,const Checks& external,bool installing,
                    Access access=Access::Settled,bool starting=false) {
    rootPath(root);
    own(p,0700);
    for(auto& f:folders)own(p/f,0700);
    for(auto f:{"work/client-config.json","maintenance.json","releases/base.json","SHA256SUMS","installation.json"})own(p/f,0600);
    check(fs::read_symlink(p/"work/bdw_shell").string()=="../current/bdw_shell","unexpected work link");
    const auto sums=manifest(p/"SHA256SUMS",false);
    check(external.empty() || sums==external,"external SHA256SUMS mismatch");
    check(object(p/"releases/base.json")==baseManifest(sums),"unexpected base manifest");
    auto cfg=object(p/"work/client-config.json"),m=object(p/"maintenance.json"),id=object(p/"installation.json");
    managerSettings(m);
    check(id.value("monitor_only",false)==monitorOnly,"unexpected installation profile");
    if(monitorOnly)
        check(m.at("enabled")==false && !present(p/"progress.json"),
              "offline monitor requires local supervision without updates");
    const bool isolated=isolatedService(id);
    if(isolated) {
        check(id.at("mode")=="systemd" && m.at("enabled")==false && !present(p/"progress.json"),
              "isolated service requires local supervision without updates");
    }
    check(cfg.at("ssl_on")=="off" &&
          cfg.at("investigation_shell_addr")=="" && cfg.at("agent_guid")==m.at("agent_guid") &&
          id.at("root")==root.string() && id.at("format")=="bdw-offline-1" && id.at("agent_guid")==m.at("agent_guid") &&
          id.at("mode")==cfg.at("deploy_mode"),"installation identity mismatch");
    if(id.contains("control_sha256")) {
        check(fileHash(p/"SHA256SUMS")==id.at("base_sha256"),"installation checksums changed");
        checkProgram(p/"bdwctl",text(id,"control_sha256"));
    } else {
        // A legacy installation has no independent local trust record.
        check(!external.empty() && !present(p/"bdwctl") && !id.contains("base_sha256"),
              "legacy installation requires its original checksums");
    }
    const auto active=activeRelease(p,id,access,m.at("enabled")==true);
    check(!installing || (active.phase=="initial" && m.at("enabled")==false),"unexpected first-install state");
    check(cfg.at("client_version")==version || cfg.at("client_version")==active.build,
          "unexpected configuration version");
    J s={{"root",root.string()},{"mode",cfg.at("deploy_mode")},{"network",cfg.at("bpf_on")},
         {"process",cfg.at("netstat_bash_on")},{"ready_ms",m.at("ready_ms")},{"observe_ms",m.at("observe_ms")}};
    for(auto k:{"server_addr","license_guid","agent_guid","device_category","if_name"})s[k]=cfg.at(k);
    validate(s,!installing,installing || starting);
    business(cfg);
    if(s.at("mode")=="systemd") {
        own(p/unitName,0600);
        check(small(p/unitName)==unit(root,m,isolated,monitorOnly),"unexpected service definition");
    }
    for(const auto& entry:sums)
        checkProgram(target(p,entry.first),entry.second,componentMode(entry.first,isolated));
    if(installing)for(const auto& name:parts) {
        if(componentMode(name,isolated)==0400)continue;
        check(runCheck(target(p,name),p,Check::Version)==name+" "+version+"\n","unexpected component version");
    }
    return {id,sums,active,installedSource(p,id)};
}
string install(const J& s,const Path& bundle) {
    validate(s);
    const Path root=text(s,"root");
    guard(root);
    const bool isolated=isolatedService(s);
    const J cfg=configure(s),m=manager(cfg,s);
    auto sums=manifest(bundle/"SHA256SUMS",true);
    Temporary stage(root.parent_path());
    const auto& p=stage.path;
    for(const auto& dir:folders)check(!::mkdir((p/dir).c_str(),0700),"cannot create work tree");
    check(fs::is_directory(fs::symlink_status(bundle/"bin")),"expected bin directory");
    string stored;
    for(auto& name:tools) {
        const Path source=bundle/"bin"/name,dest=target(p,name);
        check(fs::is_regular_file(fs::symlink_status(source)) && fs::copy_file(source,dest) &&
              !::chmod(dest.c_str(),componentMode(name,isolated)),"cannot stage program");
        if(name!=probe)stored+=sums.at(name)+"  "+name+"\n";
    }
    checkProgram(p/probe,sums.at(probe));
    sums.erase(probe);
    put(p/"SHA256SUMS",stored);
    save(p/"releases/base.json",baseManifest(sums));
    save(p/"work/client-config.json",cfg);
    save(p/"maintenance.json",m);
    const auto installer=fs::canonical("/proc/self/exe");
    check(fs::copy_file(installer,p/"bdwctl") && !::chmod((p/"bdwctl").c_str(),0500),
          "cannot stage local management tool");
    J id={{"root",root.string()},{"agent_guid",m.at("agent_guid")},
          {"mode",s.at("mode")},{"format","bdw-offline-1"},{"base_sha256",sha(stored)},
          {"control_sha256",fileHash(installer)}};
    if(isolated)id["isolated_service"]=true;
    if(monitorOnly)id["monitor_only"]=true;
    save(p/"installation.json",id);
    fs::create_symlink("releases/base",p/"current");
    fs::create_symlink("../current/bdw_shell",p/"work/bdw_shell");
    if(s.at("mode")=="systemd")put(p/unitName,unit(root,m,isolated,monitorOnly));
    verify(p,root,sums,true);
    auto net=capability(p,s.at("network")=="on");
    const auto result=runCheck(target(p,"bdw_client"),p,Check::CommandSource);
    check(result=="ebpf\n" || result=="history\n","unexpected command source probe result");
    const string source=!net.classic && result=="ebpf\n"?"ebpf":"history";
    put(p/"work/command-source",source+"\n",0400);
    id["command_source"]=source;
    save(p/"installation.new",id);
    fs::rename(p/"installation.new",p/"installation.json");
    installedSource(p,object(p/"installation.json",true));
    check(fs::remove(p/probe),"cannot remove installation helper");
    guard(root);
    stage.commit(root);
    std::cout<<net.summary<<"\nCOMMAND_SOURCE="<<source<<"\nINSTALLED_NOT_STARTED\n"<<std::flush;
    return source;
}
void uninstall(const Path& root,const Path& bundle) {
    rootPath(root);
    if(!present(root)) {std::cout<<"ALREADY_ABSENT\n";return;}
    own(root,0700);
    const auto record=root/"installation.json";
    own(record,0600);
    File lock(::open(record.c_str(),O_RDONLY|O_NOFOLLOW|O_CLOEXEC));
    lock.lock();
    Checks hashes;
    if(!bundle.empty()){hashes=manifest(bundle/"SHA256SUMS",true);hashes.erase(probe);}
    check(object(record,true).at("root")==root.string(),"incorrect installation root");
    if(present(root/"maintenance.lock"))own(root/"maintenance.lock",0600);
    File lease(::open((root/"maintenance.lock").c_str(),O_RDWR|O_CREAT|O_NOFOLLOW|O_CLOEXEC,0600));
    lease.lock();
    const auto installed=verify(root,root,hashes,false);
    const auto& id=installed.id;
    requireStopped(root);
    if(id.at("mode")=="systemd") {
        for(auto dir:{"/etc/systemd/system","/run/systemd/system","/usr/lib/systemd/system","/usr/local/lib/systemd/system","/lib/systemd/system"})
            check(!present(Path(dir)/unitName) && !present(Path(dir)/"multi-user.target.wants"/unitName),
                  "stop and disable the linked service before uninstall");
    }
    const bool isolated=isolatedService(id);
    if(!isolated && installed.source=="history")account(root,Path{},true);
    const Path archive=root.string()+".backup-"+uuid();
    publish(root,archive);
    std::cout<<"BACKUP "<<archive.string()<<'\n'<<std::flush;
    for(const auto& item:installed.base) {
        auto file=target(archive,item.first);
        checkProgram(file,item.second,componentMode(item.first,isolated));
        check(fs::remove(file),"could not remove verified component");
    }
    for(const auto& item:installed.active.files) {
        auto file=archive/"releases"/installed.active.name/item.first;
        checkProgram(file,item.second);
        check(fs::remove(file),"could not remove verified release component");
    }
    if(id.contains("control_sha256")) {
        checkProgram(archive/"bdwctl",text(id,"control_sha256"));
        check(fs::remove(archive/"bdwctl"),"could not remove local management tool");
    }
    for(auto p:{archive/"current",archive/"work/bdw_shell"})
        check(fs::is_symlink(p) && fs::remove(p),"could not remove managed link");
    if(id.at("mode")=="systemd")check(fs::remove(archive/unitName),"could not remove unit file");
    std::cout<<"UNINSTALLED\n";
}
void manage(const Path& root,const string& action) {
    check(action=="status" || action=="verify" || action=="start" || action=="stop" ||
          action=="restart" || action=="uninstall","bdwctl status|verify|start|stop|restart|uninstall");
    auto checked=verify(root,root,{},false,accessFor(action),action=="start" || action=="restart");
    const bool system=checked.id.at("mode")=="systemd";
    if(action=="status" || action=="verify") {
        std::cout<<"VERSION="<<checked.active.build<<" UPDATE="<<checked.active.phase
                 <<" MODE="<<(system?"systemd":"foreground")
                 <<" MANAGER_LOCK="<<(managerBusy(root)?"held":"free")
                 <<(checked.active.unresolved?" RECOVERY=required\n":"\nVERIFIED\n");
        return;
    }
    if(action=="uninstall") {
        std::cout<<"确认卸载 "<<root.string()<<" 并保留配置、日志和未纳管文件吗？ [y/N] "<<std::flush;
        string reply;
        if(!std::getline(std::cin,reply) || (reply!="y" && reply!="Y" && reply!="yes" && reply!="YES")) {
            std::cout<<"CANCELLED\n";
            return;
        }
        if(system){verify(root,root,{},false);service(root,"detach");}
        uninstall(root,Path{});
        return;
    }
    if(action=="stop" || action=="restart") {
        check(system,"foreground mode: stop with Ctrl+C at the running console, then use bdwctl start");
        service(root,"stop");
        if(action=="stop")return;
        verify(root,root,{},false,Access::Settled,true);
    }
    if(system){service(root,"start");return;}
    check(!managerBusy(root),"manager is already running");
    std::cout<<"前台启动，按 Ctrl+C 正常停止。\n"<<std::flush;
    const auto manager=root/managerName;
    ::execl(manager.c_str(),manager.c_str(),root.c_str(),static_cast<char*>(nullptr));
    throw Invalid("cannot launch manager");
}
// This view is local to the installer. Do not filter to the four adapters in an online profile.
void interfaces() {
    struct ifaddrs* first=nullptr;
    check(::getifaddrs(&first)==0,"cannot enumerate interfaces");
    std::unique_ptr<struct ifaddrs,decltype(&::freeifaddrs)> entries(first,::freeifaddrs);
    std::map<string,std::set<string>> cards;
    for(auto p=entries.get();p;p=p->ifa_next) {
        if(!p->ifa_name || !word(p->ifa_name,"_.-",IFNAMSIZ-1))continue;
        auto& ips=cards[p->ifa_name];
        if(!p->ifa_addr)continue;
        const auto family=p->ifa_addr->sa_family;
        const void* src=nullptr;
        if(family==AF_INET)src=&reinterpret_cast<const sockaddr_in*>(p->ifa_addr)->sin_addr;
        else if(family==AF_INET6)src=&reinterpret_cast<const sockaddr_in6*>(p->ifa_addr)->sin6_addr;
        else continue;
        char buf[INET6_ADDRSTRLEN];
        if(::inet_ntop(family,src,buf,sizeof(buf)))ips.emplace(buf);
    }
    for(const auto& [name,ips]:cards) {
        std::cout<<name<<'\t';
        if(ips.empty())std::cout<<'-';
        const char* separator="";
        for(const auto& ip:ips){std::cout<<separator<<ip;separator=", ";}
        std::cout<<'\n';
    }
}
int ping(const string& url);
int cli(int argc,char** argv) {
    const auto self=fs::canonical("/proc/self/exe");
    const auto bundle=self.parent_path();
    if(self.filename()=="bdwctl") {
        check(argc==2,"bdwctl status|verify|start|stop|restart|uninstall");
        manage(bundle,argv[1]);
        return 0;
    }
    if(argc==3 && string(argv[1])=="ping"){address(argv[2]);return ping(argv[2]);}
    if(argc==2 && string(argv[1])=="interfaces"){interfaces();return 0;}
    check(argc>=2,"expected install, account, verify or uninstall");
    const string action=argv[1];
    std::map<string,string> args;
    for(int i=2;i<argc;i+=2) {
        check(i+1<argc && args.emplace(argv[i],argv[i+1]).second,"bad options");
    }
    auto take=[&](const string& key)->string {
        auto i=args.find(key);
        if(i==args.end())return "";
        auto value=i->second;args.erase(i);
        check(!value.empty(),"empty option");
        return value;
    };
    if(action=="install" || action=="account") {
        Path site=take("--site");
        auto selection=take("--shell");
        if(selection.empty())selection=(::isatty(0) || action=="account")?"ask":"skip";
        check(!site.empty() && args.empty() && (selection=="ask" || selection=="skip"),
              "install|account --site FILE [--shell ask|skip]");
        auto s=object(site,true);
        Path root=text(s,"root");
        string source;
        if(action=="install") {
            source=install(s,bundle);
            if(monitorOnly)std::cout<<"MONITOR_ONLY TERMINAL_DISABLED\n";
            if(isolatedService(s)) {
                std::cout<<"ISOLATED_SERVICE COMMAND_HISTORY_SKIPPED\n";
                return 0;
            }
        }
        else {
            auto hashes=manifest(bundle/"SHA256SUMS",true);
            hashes.erase(probe);
            const auto installed=verify(root,root,hashes,false);
            check(!isolatedService(installed.id) && !isolatedService(s),
                  "account changes disabled for isolated service");
            source=installed.source;
        }
        if(source=="ebpf") {
            std::cout<<"EBPF COMMAND_HISTORY_SKIPPED\n";
            return 0;
        }
        if(selection=="ask") {
            try {
                File lock(::open((root/"installation.json").c_str(),O_RDONLY|O_NOFOLLOW|O_CLOEXEC));
                lock.lock();
                account(root,fs::absolute(site).parent_path(),false);
            } catch(...) {
                std::cerr<<"ACCOUNT_INCOMPLETE existing installation retained, check private files and retry account\n";
                throw;
            }
        }
    } else if(action=="uninstall") {
        Path root=take("--root");
        check(!root.empty() && args.empty(),"uninstall --root DIR");
        uninstall(root,bundle);
    } else if(action=="verify") {
        Path root=take("--root"),sums=take("--checksums"),request=take("--request");
        check(!root.empty() && args.empty(),"verify --root DIR [--checksums FILE] [--request FILE]");
        Checks external;
        if(!sums.empty()){external=manifest(sums,true);external.erase(probe);}
        auto id=verify(root,root,external,false).id;
        if(!request.empty()) {
            own(fs::absolute(request).parent_path(),0700);
            save(request,J{{"agent_guid",id.at("agent_guid")},{"max_age_seconds",900}});
        }
        std::cout<<"VERIFIED\n";
    } else throw Invalid("unknown operation");
    return 0;
}
}
int main(int argc,char** argv) {
    ::umask(0077);
    try {return bdw_install::cli(argc,argv);}
    catch(const bdw_install::Invalid& e) {std::cerr<<"FAILED "<<e.what()<<'\n';}
    catch(const nlohmann::json::exception&) {std::cerr<<"FAILED invalid JSON, field or type\n";}
    catch(const std::exception&) {std::cerr<<"FAILED filesystem or runtime check\n";}
    return 1;
}
