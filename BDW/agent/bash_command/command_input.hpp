#pragma once

#include <memory>
#include <stdexcept>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include "exec_source.h"
#include "bash_history.h"
#include "exec_merge.hpp"
#include <time.h>

namespace bdw_commands {
using Handle = std::unique_ptr<bdw_exec_source, decltype(&bdw_exec_close)>;

inline bool use_exec() {
    int fd = ::open("command-source", O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if (fd<0) {
        if (errno==ENOENT) return false; // existing installations
        throw std::runtime_error("command source inaccessible");
    }
    struct stat st{};
    char text[16];
    const bool ok=::fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_uid==::geteuid()
                  && !(st.st_mode & 0022);
    const auto n=ok?::read(fd,text,sizeof(text)):-1;
    ::close(fd);
    if (n==5 && std::string_view(text,n)=="ebpf\n") return true;
    if (n==8 && std::string_view(text,n)=="history\n") return false;
    throw std::runtime_error("invalid command source");
}

struct ExecConsumer {
    threadsafe_queue<bdw_http::AlertReport>& queue;
    ExecMerge<bdw_http::AlertReport> merge;
    void operator()(bdw_http::AlertReport&& alert) noexcept {
        try {
            static bdw_queue::AlertEnqueuer out("RealTimeCommand");
            out.submit(queue,std::move(alert),*command_history::command_watch_logger);
        } catch (...) {
            try { command_history::command_watch_logger->error("Command enqueue failed"); } catch (...) {}
        }
    }
};

inline void submit(const char* data, size_t length,const bdw_exec_meta* meta,void* user) noexcept {
    try {
        auto args=split_exec(data,length);
        if (args.empty()) return;
        auto snapshot=re2match::instance().snapshot();
        if (!snapshot) return;
        auto& consumer=*static_cast<ExecConsumer*>(user);
        bool wrapper=false;
        auto report=match(*snapshot,args,nullptr,&wrapper,meta->image);
        if (!report) return;
        const bool forwarding=argument_detail::one_of(meta->image,
            {"sudo","env","timeout","sh","bash","zsh","dash","ksh","ash"});
        const auto rule=report->rule_id.value_or("");
        consumer.merge.accept(*meta,std::move(*report),wrapper,consumer,rule,forwarding);
    } catch (...) {
        // Keep the C callback boundary noexcept. In particular never log argv.
        try { command_history::command_watch_logger->error("Command evaluation failed"); } catch (...) {}
    }
}

inline std::thread start(threadsafe_queue<bdw_http::AlertReport>& queue,int fd) {
    auto& log=*command_history::command_watch_logger;
    if (!use_exec()) {
        log.info("COMMAND_SOURCE=history"); log.flush();
        return std::thread(command_history::detect_command_history_until_stopped,
                           std::ref(queue),fd);
    }
    return std::thread([&queue,fd] {
        auto& logger = *command_history::command_watch_logger;
        while (!bdw_runtime::wait_for_stop(fd,0)) {
            Handle source(bdw_exec_open(0),bdw_exec_close);
            if (source) {
                logger.info("COMMAND_SOURCE=ebpf"); logger.flush();
                ExecConsumer consumer{queue,{}};
                while (!bdw_runtime::wait_for_stop(fd,0)) {
                    if (bdw_exec_poll(source.get(),75,submit,&consumer)<0) break;
                    timespec t{};
                    if (!clock_gettime(CLOCK_MONOTONIC,&t))
                        consumer.merge.expire(t.tv_sec*1000000000ULL+t.tv_nsec,consumer);
                }
                consumer.merge.flush(consumer);
                if (bdw_runtime::wait_for_stop(fd,0)) return;
                source.reset();
            }
            logger.error("COMMAND_SOURCE=ebpf unavailable; network and file monitoring continue; no history fallback");
            logger.flush();
            if (bdw_runtime::wait_for_stop(fd,60000)) return;
        }
    });
}
} // namespace bdw_commands
