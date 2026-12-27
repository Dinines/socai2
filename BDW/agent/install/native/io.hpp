#pragma once
#include <nlohmann/json.hpp>
#include <openssl/sha.h>
#include <sys/file.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <fcntl.h>
#include <unistd.h>
#include <elf.h>
#include <linux/fs.h>
#include <arpa/inet.h>
#include <net/if.h>
#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace bdw_install {
namespace fs = std::filesystem;
using Path = fs::path;
using J = nlohmann::json;
using std::string;
struct Invalid : std::runtime_error { using runtime_error::runtime_error; };
inline void check(bool ok, const string& why) { if (!ok) throw Invalid(why); }
constexpr size_t limit = 65536;

struct File {
    int fd;
    explicit File(int descriptor) : fd(descriptor) { check(fd >= 0, "cannot open file"); }
    File(const File&) = delete;
    File& operator=(const File&) = delete;
    ~File() { if (fd >= 0) ::close(fd); }
    void lock() const { check(!::flock(fd, LOCK_EX|LOCK_NB), "busy or running, stop first"); }
    struct stat stat() const {
        struct stat st{};
        check(!::fstat(fd,&st), "cannot stat file");
        return st;
    }
    void write(const string& s) const {
        size_t done=0;
        while (done<s.size()) {
            auto n=::write(fd,s.data()+done,s.size()-done);
            if (n<0 && errno==EINTR) continue;
            check(n>0,"write failed");
            done+=size_t(n);
        }
    }
};
inline bool present(const Path& p) {
    struct stat st{};
    if (!::lstat(p.c_str(),&st)) return true;
    check(errno==ENOENT,"inaccessible path");
    return false;
}
inline void own(const Path& p, mode_t mode) {
    struct stat st{};
    check(!::lstat(p.c_str(), &st) && st.st_uid==::geteuid() &&
          (mode==0700 ? S_ISDIR(st.st_mode) : S_ISREG(st.st_mode) && st.st_nlink==1) &&
          (st.st_mode&07777)==mode,"check owner, file type and private permissions");
}
inline string small(const Path& p, size_t maximum=limit) {
    File f(::open(p.c_str(),O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK));
    auto st=f.stat();
    check(S_ISREG(st.st_mode) && st.st_size>=0 && size_t(st.st_size)<=maximum,"expected small regular file");
    string v(size_t(st.st_size)+1,'\0');
    size_t got=0;
    while (got<v.size()) {
        auto n=::read(f.fd,v.data()+got,v.size()-got);
        if (n<0 && errno==EINTR) continue;
        check(n>=0,"read failed");
        if (!n) break;
        got+=size_t(n);
    }
    check(got==size_t(st.st_size),"file changed while reading");
    v.resize(got);
    return v;
}
inline J object(const Path& p, bool secret=false) {
    if (secret) {
        own(fs::absolute(p).parent_path(),0700);
        own(p,0600);
    }
    std::vector<std::set<string>> keys;
    auto x=J::parse(small(p),[&](int depth,J::parse_event_t ev,J& v) {
        using E=J::parse_event_t;
        check(depth<80,"JSON too deep");
        if (ev==E::object_start) keys.emplace_back();
        if (ev==E::key) check(keys.back().insert(v.get<string>()).second,"duplicate JSON field");
        if (ev==E::object_end) keys.pop_back();
        return true;
    });
    check(x.is_object(),"expected JSON object");
    return x;
}
inline void put(const Path& p,const string& value,mode_t mode=0600) {
    File f(::open(p.c_str(),O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC|O_WRONLY,0600));
    try {
        f.write(value);
        check(!::fchmod(f.fd,mode) && !::fsync(f.fd),"cannot save file");
    } catch (...) { ::unlink(p.c_str()); throw; }
}
inline void save(const Path& p,const J& j) {
    auto s=j.dump();
    check(s.size()<=limit,"generated configuration too large");
    put(p,s);
}
inline void publish(const Path& from,const Path& to) {
    check(!::syscall(SYS_renameat2,AT_FDCWD,from.c_str(),AT_FDCWD,to.c_str(),RENAME_NOREPLACE),
          "exclusive publish failed, verify destination and renameat2 support");
}
struct Temporary {
    Path path;
    explicit Temporary(const Path& parent) {
        string s=(parent/".bdw-stage-XXXXXX").string();
        check(::mkdtemp(s.data()),"cannot create staging directory");
        path=s;
    }
    Temporary(const Temporary&)=delete;
    ~Temporary() { if(!path.empty()){ std::error_code ec; fs::remove_all(path,ec); } }
    void commit(const Path& target) { publish(path,target);path.clear(); }
};
inline string hex(const unsigned char* b, size_t n) {
    static constexpr char digits[]="0123456789abcdef";
    string out;
    for (size_t i=0;i<n;++i) { out+=digits[b[i]>>4];out+=digits[b[i]&15]; }
    return out;
}
inline string sha(const string& data) {
    unsigned char hash[32];
    SHA256_CTX h;
    SHA256_Init(&h);SHA256_Update(&h,data.data(),data.size());SHA256_Final(hash,&h);
    return hex(hash,32);
}
inline string fileHash(const Path& p) {
    File f(::open(p.c_str(),O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK));
    check(S_ISREG(f.stat().st_mode),"unexpected binary type");
    SHA256_CTX h;
    SHA256_Init(&h);
    char buf[65536];
    for (;;) {
        auto n=::read(f.fd,buf,sizeof(buf));
        if(n<0 && errno==EINTR)continue;
        check(n>=0,"binary read failed");
        if(!n)break;
        SHA256_Update(&h,buf,size_t(n));
    }
    unsigned char hash[32];SHA256_Final(hash,&h);
    return hex(hash,32);
}
inline string uuid() {
    File in(::open("/dev/urandom",O_RDONLY|O_CLOEXEC));
    unsigned char b[16];
    check(::read(in.fd,b,sizeof(b))==sizeof(b),"local randomness unavailable");
    b[6]=(b[6]&15)|64; b[8]=(b[8]&63)|128;
    auto s=hex(b,16);
    return s.substr(0,8)+"-"+s.substr(8,4)+"-"+s.substr(12,4)+"-"+s.substr(16,4)+"-"+s.substr(20);
}
inline void rootPath(const Path& p) {
    check(p.is_absolute() && p.has_filename() && p.lexically_normal()==p &&
          p.string().find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/_-.")==string::npos &&
          fs::canonical(p.parent_path())==p.parent_path() && fs::is_directory(p.parent_path()),
          "use an absolute root with a real parent and no symlinks");
}
inline void checkProgram(const Path& p,const string& digest,mode_t mode=0500) {
    own(p,mode);
    check(fileHash(p)==digest,"SHA256 mismatch for "+p.filename().string());
    File f(::open(p.c_str(),O_RDONLY|O_NOFOLLOW|O_CLOEXEC));
    const auto size=uint64_t(f.stat().st_size);
    auto read=[&](auto& v,uint64_t off) {
        check(off<=size && sizeof(v)<=size-off &&
              ::pread(f.fd,&v,sizeof(v),off)==ssize_t(sizeof(v)), "invalid ELF boundaries");
    };
    Elf64_Ehdr h{};read(h,0);
    check(!std::memcmp(h.e_ident,"\177ELF\2\1\1",7) &&
          (h.e_ident[EI_OSABI]==ELFOSABI_NONE || h.e_ident[EI_OSABI]==ELFOSABI_LINUX) &&
          h.e_machine==EM_X86_64 && (h.e_type==ET_EXEC || h.e_type==ET_DYN) &&
          h.e_phentsize==sizeof(Elf64_Phdr) && h.e_phnum>0 && h.e_phnum<PN_XNUM &&
          h.e_phoff>=sizeof(h) && h.e_phoff<=size && h.e_phnum*sizeof(Elf64_Phdr)<=size-h.e_phoff,
          "expected x86_64 Linux ELF");
    bool exec=false;
    for (unsigned i=0;i<h.e_phnum;++i) {
        Elf64_Phdr ph{};read(ph,h.e_phoff+i*sizeof(ph));
        check(ph.p_offset<=size && ph.p_filesz<=size-ph.p_offset && ph.p_type!=PT_INTERP,"expected static ELF");
        if(ph.p_type==PT_LOAD && (ph.p_flags&PF_X) && ph.p_filesz) exec=true;
        if(ph.p_type==PT_DYNAMIC) {
            for(size_t j=0;j+sizeof(Elf64_Dyn)<=ph.p_filesz;j+=sizeof(Elf64_Dyn)) {
                Elf64_Dyn dy{};read(dy,ph.p_offset+j);
                check(dy.d_tag!=DT_NEEDED,"shared dependency");
                if(!dy.d_tag) break;
            }
        }
    }
    check(exec,"no executable segment");
}
} // namespace bdw_install
