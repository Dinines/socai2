#pragma once
#include "io.hpp"
#include "defaults.hpp"

namespace bdw_install {
constexpr char version[]="ebpf1.0.2-rc.10";
constexpr char unitName[]="bdw_maintenance.service";
inline bool alnum(char c) {
    return ('a'<=c && c<='z') || ('A'<=c && c<='Z') || ('0'<=c && c<='9');
}
inline bool word(const string& s,const string& other,size_t maxSize) {
    return !s.empty() && s.size()<=maxSize && std::all_of(s.begin(),s.end(),
        [&](char c){return alnum(c) || other.find(c)!=string::npos;});
}
inline bool number(const J& j,int low,int high) {
    return j.is_number_integer() && j>=low && j<=high;
}
inline string text(const J& j,const string& key) {
    check(j.contains(key) && j.at(key).is_string(),"missing string "+key);
    auto s=j.at(key).get<string>();
    string low=s;
    for(auto& c:low) if(c>='A' && c<='Z')c+=32;
    check(!s.empty() && s.front()!=' ' && s.back()!=' ' &&
          low.find("placeholder")==string::npos &&
          std::none_of(s.begin(),s.end(),[](unsigned char c){return c<32 || c==127;}),
          "invalid "+key);
    return s;
}
inline void address(const string& url) {
    auto pos=url.find(':',7);
    check(url.rfind("http://",0)==0 && pos!=string::npos,"expected http://host:port");
    auto host=url.substr(7,pos-7), port=url.substr(pos+1);
    check(word(host,".-",253) && !port.empty() && port.size()<=5 &&
          port.find_first_not_of("0123456789")==string::npos &&
          std::stoi(port)>0 && std::stoi(port)<65536,"invalid server_addr");
    if(host.find_first_not_of(".0123456789")==string::npos) {
        in_addr ip{};
        check(::inet_pton(AF_INET,host.c_str(),&ip)==1 && ip.s_addr!=INADDR_ANY,"invalid IPv4 destination");
    } else {
        std::istringstream in(host);
        check(host.back()!='.',"invalid host");
        string label;
        while(std::getline(in,label,'.'))
            check(!label.empty() && label.size()<=63 && alnum(label.front()) && alnum(label.back()),"invalid host");
    }
}
inline void recovery(const J& opt) {
    check(opt.is_object() && opt.size()==3 && number(opt.at("limit"),1,10) &&
          number(opt.at("delay_seconds"),1,300) && number(opt.at("window_seconds"),10,86400) &&
          opt.at("delay_seconds")<opt.at("window_seconds"),"invalid recovery settings");
}
// Same contract as ScheduledRestart. A missing field disables old policies.
// Never fill in a missing value and implicitly enable a restart on upgrade.
inline void scheduledRestart(const J& opt) {
    if(number(opt,0,0))return;
    check(opt.is_object(),"invalid scheduled_restart");
    if(!opt.contains("interval_seconds"))return;
    const auto& interval=opt.at("interval_seconds");
    check(number(interval,0,2147483647),"invalid scheduled_restart interval");
    if(interval==0 || !opt.contains("spread_seconds") || !opt.contains("retry_seconds") ||
       !opt.contains("drain_ms"))return;
    check(opt.size()==4 && number(opt.at("spread_seconds"),0,interval.get<int>()) &&
          number(opt.at("retry_seconds"),1,2147483647) && number(opt.at("drain_ms"),1,3600000),
          "invalid scheduled_restart policy");
}
inline bool isolatedService(const J& settings) {
    if(!settings.contains("isolated_service"))return false;
    const auto& value=settings.at("isolated_service");
    check(value.is_boolean(),"isolated_service must be boolean");
    return value.get<bool>();
}
inline void validate(const J& site,bool installed=false,bool requireInterface=true) {
    static const std::set<string> allowed={"root","mode","server_addr","license_guid","device_category",
        "agent_guid","if_name","process","network","ready_ms","observe_ms","file_ioc_detection","template",
        "recovery","scheduled_restart","isolated_service"};
    for(auto it=site.begin();it!=site.end();++it)check(allowed.count(it.key()),"unknown site field");
    rootPath(text(site,"root"));
    auto mode=text(site,"mode");
    check(mode=="foreground" || mode=="systemd","invalid mode");
    check(!isolatedService(site) || mode=="systemd","isolated_service requires systemd");
    if(isolatedService(site)) {
        const auto destination=text(site,"root")+"/";
        check(destination.rfind("/tmp/",0)!=0 && destination.rfind("/var/tmp/",0)!=0,
              "isolated service needs a persistent directory outside private temporary mounts");
    }
    address(text(site,"server_addr"));
    auto license=text(site,"license_guid");
    check(alnum(license.front()) && word(license,"_.:-",100),"invalid license_guid");
    const auto cat=text(site,"device_category");
    check(cat.size()<=50 && std::all_of(cat.begin(),cat.end(),[](unsigned char c){return c>=33 && c<=126;}),"invalid device_category");
    if(site.contains("agent_guid")) {
        auto id=text(site,"agent_guid");
        check(alnum(id.front()) && word(id,"_.-",100),"invalid agent_guid");
    }
    for(auto key:{"ready_ms","observe_ms"})check(number(site.at(key),1,600000),"invalid timing");
    for(auto key:{"network","process"})check(site.at(key)=="on" || site.at(key)=="off","invalid switch");
    if(site.contains("recovery"))recovery(site.at("recovery"));
    if(site.contains("scheduled_restart"))scheduledRestart(site.at("scheduled_restart"));
    const auto& names=site.at("if_name");
    bool enabled=site.at("network")=="on";
    check(names.is_array() && names.size()<=1 && (enabled?!names.empty():installed||names.empty()),"if_name must match network");
    if(!names.empty()) {
        auto name=names.at(0).get<string>();
        check(word(name,"_.-",15) && name!="." && name!=".." && name!="eth_placeholder","invalid interface");
        if(enabled && requireInterface)check(::if_nametoindex(name.c_str()),"interface not found");
    }
}
inline bool strings(const J& j) {
    return j.is_string() || (j.is_array() && std::all_of(j.begin(),j.end(),[](const J& x){return x.is_string();}));
}
inline void business(const J& cfg) {
    const auto& settings=cfg.at("static_config");
    check(settings.is_object() && settings.contains("file_ioc_detection"),"missing file_ioc_detection");
    for(auto k:{"file_check_list","file_watch_list","file_check_extension"})
        check(strings(settings.at(k)),"invalid file list");
    for(auto k:{"file_ioc_detection","file_check_freq","rules_update","schedule_investigation","agent_monitor_freq",
                "bin_validate","cache_sync","host_info","inv_task_freq","license_validate","traffic_report",
                "outbound_idle_sec","inv_workers","inv_timeout_sec"}) {
        if(!settings.contains(k))continue;
        const string name=k;
        const bool zero=name=="file_ioc_detection" || name=="file_check_freq" || name=="rules_update" || name=="schedule_investigation";
        int hi=name=="inv_workers"?50:name=="outbound_idle_sec"?86400:name=="inv_timeout_sec"?2147483:2147483647;
        check(number(settings.at(k),zero?0:1,hi),"invalid "+name);
    }
    for(auto k:{"command_line_config","net_ioc"}) {
        const auto& v=cfg.at(k);
        check(v.is_object() && std::all_of(v.begin(),v.end(),strings),"invalid configuration section");
    }
    const auto& n=cfg.at("net_ioc");
    check(n.contains("black_list_hs_rule") && n.contains("white_list_hs_rule"),"missing network lists");
    check(strings(cfg.at("command_ioc")) && cfg.at("file_ioc").is_array(),"invalid rules");
    for(const auto& x:cfg.at("file_ioc"))check(x.is_object() && x.at("id").is_number_integer() &&
        x.at("file_name").is_string() && x.at("full_path").is_string() && x.at("md5").is_string(),"invalid file rule");
    for(auto k:{"rule_guid","rule_version","ssl_key","server_addr_ssl","host_status","sys_module","rc_d","net_summary_on"})
        check(cfg.at(k).is_string(),"invalid business field");
    if(cfg.contains("kernel_module_reference_sig_key"))
        check(cfg.at("kernel_module_reference_sig_key").is_string(),"invalid module reference");
}
inline void fill(J& j,const string& key,const J& value) {if(!j.contains(key)) j[key]=value;}
inline J configure(const J& site) {
    J cfg=J::object();
    if(site.contains("template")) {
        Path tpl=text(site,"template");
        check(tpl.is_absolute(),"use absolute template path");
        cfg=object(tpl,true);
        check(!cfg.contains("ssl_on") || cfg.at("ssl_on")=="off","unsupported SSL template");
    }
    for(auto k:{"license_guid","server_addr","device_category","if_name"})cfg[k]=site.at(k);
    cfg["agent_guid"]=site.contains("agent_guid")?site.at("agent_guid").get<string>():uuid();
    cfg["deploy_mode"]=site.at("mode"); cfg["client_version"]=version;
    cfg["bpf_on"]=site.at("network"); cfg["netstat_bash_on"]=site.at("process");
    cfg["ssl_on"]="off";
    for(auto k:{"ssl_key","server_addr_ssl","investigation_shell_addr","host_status","rule_guid","rule_version"}) cfg[k]="";
    cfg.erase("base_host_id");
    Path work=Path(text(site,"root"))/"work";
    fill(cfg,"net_summary_on","off"); fill(cfg,"sys_module",(work/"modules").string());fill(cfg,"rc_d",(work/"rc").string());
    for(auto key:{"net_ioc","static_config","command_line_config"}) {
        fill(cfg,key,J::object());
        check(cfg.at(key).is_object(),"invalid business template section");
    }
    for(auto key:{"command_ioc","file_ioc"})fill(cfg,key,J::array());
    for(auto key:{"black_list_hs_rule","white_list_hs_rule"})fill(cfg["net_ioc"],key,J::array());
    auto& s=cfg["static_config"];
    for(auto k:{"file_watch_list","file_check_list","file_check_extension"})fill(s,k,J::array());
    if(site.contains("file_ioc_detection"))s["file_ioc_detection"]=site.at("file_ioc_detection");
    const auto defaults=J::parse(defaultCollections);
    for(auto it=defaults.begin();it!=defaults.end();++it)fill(cfg["command_line_config"],it.key(),it.value());
    business(cfg);
    return cfg;
}
inline J manager(const J& cfg,const J& site) {
    J m={{"enabled",false},{"agent_guid",cfg.at("agent_guid")},{"ready_ms",site.at("ready_ms")},{"observe_ms",site.at("observe_ms")}};
    if(site.contains("recovery"))m["recovery"]=site.at("recovery");
    if(site.contains("scheduled_restart"))m["scheduled_restart"]=site.at("scheduled_restart");
    return m;
}
inline string unit(const Path& root,const J& m,bool isolated=false,bool monitor=false) {
    string limits,restart="Restart=no\n";
    if(m.contains("recovery")) {
        const auto& opt=m.at("recovery");
        recovery(opt);
        limits="StartLimitIntervalSec="+opt.at("window_seconds").dump()+"\nStartLimitBurst="+
               std::to_string(1+opt.at("limit").get<int>())+"\n";
        restart="Restart=on-failure\nRestartPreventExitStatus=2\nRestartSec="+opt.at("delay_seconds").dump()+"\n";
    }
    return "[Unit]\nDescription=BDW client local supervisor\nAfter=network-online.target\nWants=network-online.target\n"+limits+"\n"
           "[Service]\nType=simple\n"+(isolated?"PrivateTmp=yes\n":"")+
           "WorkingDirectory="+root.string()+"\n"+
           (monitor?"ExecStartPre="+(root/"bdwctl").string()+" verify\n":"")+
           "ExecStart="+(root/"bdw_maintenance").string()+" "+root.string()+
           "\nUMask=0077\nKillMode=mixed\nTimeoutStopSec="+std::to_string(m.at("ready_ms").get<int>()*2)+
           "ms\n"+restart+"StandardOutput=null\nStandardError=journal\n\n[Install]\nWantedBy=multi-user.target\n";
}
} // namespace bdw_install
