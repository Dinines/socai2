#include <httplib.h>
#include <csignal>
#include <unistd.h>

namespace bdw_install {
// Separate, stateless CLI call. The alarm covers DNS and slow partial replies too.
int ping(const std::string& url) {
    std::signal(SIGALRM, [](int){ ::_exit(4); });
    ::alarm(6);
    httplib::Client client(url);
    client.set_connection_timeout(3);
    client.set_read_timeout(3);
    client.set_write_timeout(3);
    client.set_follow_location(false);
    client.set_decompress(false);
    const std::string pong="BDW_PONG";
    std::string received;
    bool wrong=false;
    auto result=client.Get("/AgentPing",
        [&](const httplib::Response& r) {
            wrong=r.status!=200;
            return !wrong;
        },
        [&](const char* bytes,size_t count) {
            if(count>pong.size()-received.size() ||
               pong.compare(received.size(),count,bytes,count)!=0) {
                wrong=true;
                return false;
            }
            received.append(bytes,count);
            return true;
        });
    ::alarm(0);
    if(wrong)return 3;
    if(!result)return 4;
    return result->status==200 && received==pong ? 0 : 3;
}
} // namespace bdw_install
