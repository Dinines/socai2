#pragma once
#include "io.hpp"

namespace bdw_install {
// The administrator supplies site policy explicitly. Never evaluate login files.
enum class State { missing, present, conflict };
inline string compact(const string& s) {
    string o;
    for(char c:s) if(c!=' ' && c!='\t' && c!='\r' && c!='\'' && c!='"')o+=c;
    return o;
}
inline State inspect(const string& bytes,bool profile) {
    bool defined=false,bound=false,other=false;
    std::istringstream in(bytes);
    string row;
    while(std::getline(in,row)) {
        auto line=compact(row.substr(0,row.find('#')));
        if(line.empty())continue;
        if(profile) {
            if((line.find("source")!=string::npos || line.front()=='.' || line.find("&&.")!=string::npos ||
                line.find(";.")!=string::npos || line.find("then.")!=string::npos) &&
               line.find(".bashrc")!=string::npos)return State::present;
            continue;
        }
        defined|=line.find("capture_command()")!=string::npos || line.find("functioncapture_command")!=string::npos;
        if(line.find("PROMPT_COMMAND")!=string::npos && line.find('=')!=string::npos) {
            if(line.find("capture_command")!=string::npos)bound=true;
            else other=true;
        }
    }
    if(defined && bound)return State::present;
    return defined || bound || other ? State::conflict : State::missing;
}
inline Path accountHome() {
    const auto* h=::getenv("HOME");
    check(h && *h,"HOME required for account configuration");
    Path home=h;
    struct stat st{};
    check(home.is_absolute() && home!="/" && fs::canonical(home)==home &&
          !::lstat(home.c_str(),&st) && S_ISDIR(st.st_mode) && st.st_uid==::geteuid() &&
          !(st.st_mode&0022),"HOME must be an owned, non-writable-by-others directory");
    return home;
}
struct LoginFile {
    Path path;
    bool exists;
    struct stat st{};
    string original;
    explicit LoginFile(const Path& f):path(f),exists(present(f)) {
        if(!exists)return;
        check(!::lstat(f.c_str(),&st) && S_ISREG(st.st_mode) && st.st_uid==::geteuid() &&
              st.st_nlink==1 && !(st.st_mode&07022),"unsafe account file, unchanged");
        original=small(f,1024*1024);
        check(original.find('\0')==string::npos,"unexpected binary login file");
    }
    void write(const string& content,bool removeEmpty=false) const {
        Temporary stage(path.parent_path());
        auto replacement=stage.path/"new";
        put(replacement,content,exists?st.st_mode&0777:0600);
        if(exists && st.st_gid!=::getegid())
            check(!::chown(replacement.c_str(),uid_t(-1),st.st_gid),"cannot retain file group");
        if(!exists) { publish(replacement,path);return; }
        LoginFile latest(path);
        check(latest.exists && latest.st.st_ino==st.st_ino && latest.st.st_dev==st.st_dev &&
              latest.st.st_mode==st.st_mode && latest.original==original,"account file changed, retry");
        if(removeEmpty && content.empty())fs::remove(path);
        else fs::rename(replacement,path);
    }
};
inline void account(const Path& root,const Path& policy,bool remove) {
    auto record=root/"account";
    if(!present(record) && remove)return;
    if(!remove) {
        if(!present(policy/"bashrc.txt") || !present(policy/"bash_profile.txt"))
            std::cerr<<"本包未带齐本站命令记录配置。缺少模板的项目将跳过，见 SITE_TEMPLATE_MISSING。\n";
        std::cerr<<"是否记录当前账号的 Bash 命令行执行？（会检查历史记录与登录加载设置）[y/N] "<<std::flush;
        string answer;
        // Leave the next answer in stdin for the parent wizard, including piped input.
        for(;;) {
            char ch;
            auto n=::read(STDIN_FILENO,&ch,1);
            if(n<0 && errno==EINTR)continue;
            if(n!=1 || ch=='\n')break;
            if(ch!='\r' && answer.size()<4)answer+=ch;
        }
        if(answer!="y" && answer!="Y" && answer!="yes" && answer!="YES") {
            std::cout<<"COMMAND_HISTORY_SKIPPED\n";return;
        }
    }
    auto home=accountHome();
    File mutex(::open(home.c_str(),O_RDONLY|O_NOFOLLOW|O_DIRECTORY|O_CLOEXEC));
    mutex.lock();
    if(present(record))own(record,0700);
    for(bool profile:{false,true}) {
        const string name=profile?"bash_profile":"bashrc";
        auto receipt=record/(name+".json");
        const auto path=home/("."+name);
        if(remove) {
            if(!present(receipt))continue;
            auto r=object(receipt,true);
            check(r.at("home")==home.string(),"use initial account HOME for uninstall");
            LoginFile old(path);
            auto block=small(record/(name+".block"),limit+512);
            check(!block.empty() && sha(block)==r.at("sha256"),"invalid account receipt");
            auto i=old.original.find(block);
            if(i==string::npos || old.original.find(block,i+1)!=string::npos) {
                std::cout<<name<<" UNCHANGED_OR_EDITED_KEPT\n";continue;
            }
            string after=old.original;
            after.erase(i,block.size());
            old.write(after,!r.at("existed").get<bool>());
            std::cout<<name<<" MANAGED_BLOCK_REMOVED\n";
            continue;
        }
        LoginFile file(path);
        auto state=inspect(file.original,profile);
        if(state==State::present){std::cout<<name<<" ALREADY_CONFIGURED\n";continue;}
        if(state==State::conflict || present(receipt) || file.original.find("# BDW managed ")!=string::npos ||
           (profile && !file.exists && (present(home/".bash_login") || present(home/".profile")))) {
            std::cout<<name<<" CONFLICT_KEPT\n";continue;
        }
        const Path tpl=policy/(name+".txt");
        if(!present(tpl)){std::cout<<name<<" SITE_TEMPLATE_MISSING\n";continue;}
        own(policy,0700);own(tpl,0600);
        string payload=small(tpl);
        check(payload.find('\0')==string::npos && payload.find("# BDW managed ")==string::npos &&
              inspect(payload,profile)==State::present,"site policy missing expected fields");
        if(!present(record))check(!::mkdir(record.c_str(),0700),"cannot create account backup");
        const auto id=uuid();
        string block="\n# BDW managed "+id+" begin\n"+payload+"\n# BDW managed "+id+" end\n";
        if(file.exists)put(record/(name+".original"),file.original);
        put(record/(name+".block"),block);
        save(receipt,J{{"home",home.string()},{"sha256",sha(block)},{"existed",file.exists}});
        file.write(file.original+block);
        std::cout<<name<<" ADDED_REOPEN_SESSION\n";
    }
}
} // namespace bdw_install
