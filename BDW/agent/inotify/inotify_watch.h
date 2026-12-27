//
// Created by lychee on 25-3-17.
//

#ifndef BDW_HTTP_INOTIFY_WATCH_H
#define BDW_HTTP_INOTIFY_WATCH_H

#include "../sys/lazy_logger.h"
#include "../sys/collector_startup.h"
#include <fcntl.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <map>
#include <set>
#include <unordered_set>

#include <cerrno>
#include <climits>
#include <cstdint>
#include <poll.h>
#include <sys/inotify.h>
#include <sys/stat.h>
#include <unistd.h>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <utility>
#include "thread_queue.h"
#include "alert_enqueue.h"
#include "stop_wait.h"
#include "nlohmann/json.hpp"
#include "spdlog/sinks/rotating_file_sink.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "spdlog/spdlog.h"

#include "http_stru.h"
//#include "logger/file_watch_logger.h"
namespace inotify_watch {
    inline constexpr bdw_log::LazyLogger inotify_watch_logger{[]() -> bdw_log::LoggerPtr& {
        static auto instance = spdlog::rotating_logger_mt("inotify_watch", "logs/inotify_watch.log", 1048576 * 20, 3);
        return instance;
    }};

#define S_IN_CREATE "CREATE |"
#define S_IN_DELETE "DELETE |"
#define S_IN_DELETE_SELF "DELETE_SELF |"
#define S_IN_ISDIR "ISDIR |"
#define S_IN_MODIFY "MODIFY |"
#define S_IN_UNMOUNT "FS_UNMOUNT |"


//struct inotify_prop {
//    /* data */
//
//    char file_type[2] = {0};
//    char mime_type[8] = {0};
//    //   uint32_t size = 5;
//    //   char md5[1];
//    uid_t owner = 0;
//    uid_t group = 0;
//    char permissions[11] = {0};
//    char modified_type[32] = {0};
//
//    char file_name[64] = {0};
//    char file_path[128] = {0};
//
//
//};

//void stat_file_info(std::string &file_path,
//                    const char *filename,
//                    inotify_prop &inotify_e,
//                    int leng) {
////    std::string file_abs_path;
////    if (endswith(file_path, '/')) {
////        file_abs_path = file_path + filename;
////    } else {
////        file_abs_path = file_path + "/" + filename;
////    }
////    struct stat fileStat;
////    if (stat(file_abs_path.c_str(), &fileStat) == 0) {
//        strncpy(inotify_e.file_name, filename, 32 > leng ? leng : 32);
//        inotify_e.file_name[31] = '\0';
//        strncpy(
//                inotify_e.file_path, file_path.c_str(), 64 > file_path.length() ? file_path.length() : 64);
//        inotify_e.file_path[63] = '\0';
////        memset(inotify_e.permissions, '-', (sizeof inotify_e.permissions - 1));
////        memset(inotify_e.file_type, '-', (sizeof inotify_e.file_type - 1));
////        inotify_e.owner = fileStat.st_uid;
////        inotify_e.group = fileStat.st_gid;
//
//        // memset(str, '-', (sizeof str - 1));
//        // std::cout<<f
//        //文件类型
////        if (S_ISREG(fileStat.st_mode)) inotify_e.file_type[0] = 'r';
////        if (S_ISDIR(fileStat.st_mode)) inotify_e.file_type[0] = 'd';
////        if (S_ISCHR(fileStat.st_mode)) inotify_e.file_type[0] = 'c';
////        if (S_ISBLK(fileStat.st_mode)) inotify_e.file_type[0] = 'b';
////        if (S_ISFIFO(fileStat.st_mode)) inotify_e.file_type[0] = 'f';
////        if (S_ISLNK(fileStat.st_mode)) inotify_e.file_type[0] = 'l';
////        if (S_ISSOCK(fileStat.st_mode)) inotify_e.file_type[0] = 's';
//
////        //本用户的文件权限
////        if (fileStat.st_mode & S_IRUSR) inotify_e.permissions[1] = 'r';
////        if (fileStat.st_mode & S_IWUSR) inotify_e.permissions[2] = 'w';
////        if (fileStat.st_mode & S_IXUSR) inotify_e.permissions[3] = 'x';
////
////        //本用户的组的文件权限
////        if (fileStat.st_mode & S_IRGRP) inotify_e.permissions[4] = 'r';
////        if (fileStat.st_mode & S_IWGRP) inotify_e.permissions[5] = 'w';
////        if (fileStat.st_mode & S_IXGRP) inotify_e.permissions[6] = 'x';
////
////        //其他用户的文件权限
////        if (fileStat.st_mode & S_IROTH) inotify_e.permissions[7] = 'r';
////        if (fileStat.st_mode & S_IWOTH) inotify_e.permissions[8] = 'w';
////        if (fileStat.st_mode & S_IXOTH) inotify_e.permissions[9] = 'x';
////    }
//}

    static void generate_inotify_alert(std::uint32_t mask, const std::string& path,
                                       const std::string& name, bdw_http::AlertReport& report) {
        report.folder_path = path;
        report.file_name = name;
        report.timestamp = common_func::now();
        report.alert_level = "watching";
        report.detection_source = bdw_http::DetectionSource::RealTimeFileWatching;
        report.alert_template_category = bdw_http::AlertTemplate::FolderWatching;
        std::string action;
        if (mask & IN_ISDIR) action.append(S_IN_ISDIR);
        if (mask & IN_CREATE) action.append(S_IN_CREATE);
        else if (mask & IN_MODIFY) action.append(S_IN_MODIFY);
        else if (mask & IN_UNMOUNT) action.append(S_IN_UNMOUNT);
        else {
            if (mask & IN_DELETE) action.append(S_IN_DELETE);
            if (mask & IN_DELETE_SELF) action.append(S_IN_DELETE_SELF);
        }
        report.file_event = action;
    }

#define BUF_LEN (10 * (sizeof(struct inotify_event) + NAME_MAX + 1))


    bool endsWithExtension(const std::string &A, const std::unordered_set<std::string> &extension) {
        if (A.empty()) {
            return false;
        }
        for (const auto &ext: extension) {
            if (ext.empty()) continue;
            if (A.size() < ext.size()) continue;
            size_t startPos = A.size() - ext.size();
            if (A.compare(startPos, ext.size(), ext) == 0) {
                return true;
            }
        }
        return extension.find("") != extension.end();
    }

    inline bool submit_inotify_alert(struct inotify_event *event,
                                     std::string &path,
                                     const std::unordered_set<std::string> &extensions,
                                     std::set<std::string> &all,
                                     threadsafe_queue<bdw_http::AlertReport> &alert_queue,
                                     bdw_queue::AlertEnqueuer &enqueuer,
                                     spdlog::logger &logger,
                                     std::int64_t now_ms) {
        const std::string file_name = event->name;
        if (!endsWithExtension(file_name, extensions)) {
            return false;
        }
        // A rename is observed at its destination only. It shares the CREATE
        // identity even if the kernel supplied a different move cookie.
        const std::uint32_t mask = (event->mask & IN_MOVED_TO)
            ? (event->mask & ~IN_MOVED_TO) | IN_CREATE : event->mask;
        const auto bucket = now_ms / (5 * 60 * 1000);
        // NUL separates fields unambiguously for all Linux path components.
        const auto event_index = path + '\0' + std::to_string(mask) + '\0' +
                                 file_name + '\0' + std::to_string(bucket);
        if (all.find(event_index) != all.end()) {
            return false;
        }

        bdw_http::AlertReport alert;
        generate_inotify_alert(mask, path, file_name, alert);
        if (!enqueuer.submit(alert_queue, alert, logger)) {
            return false;
        }

        if (all.size() == 2000) {
            all.clear();
        }
        all.insert(event_index);
        const nlohmann::json j_alert = alert;
        logger.warn("send generate_inotify_alert succ {} ", j_alert.dump(4));
        return true;
    }

    // The watcher alone owns the descriptors and paths. A failed add is retried
    // on the next successful reload, even when the file contents are unchanged.
    inline bool refresh_watches(int fd, int stop_fd,
                                const std::unordered_set<std::string>& folders,
                                std::map<int, std::string>& watches) {
        auto missing = folders;
        for (auto it = watches.begin(); it != watches.end();) {
            if (bdw_runtime::wait_for_stop(stop_fd, 0)) return false;
            if (missing.erase(it->second)) {
                ++it;
            } else {
                ::inotify_rm_watch(fd, it->first);
                it = watches.erase(it);
            }
        }
        for (const auto& path : missing) {
            if (bdw_runtime::wait_for_stop(stop_fd, 0)) return false;
            const int wd = ::inotify_add_watch(fd, path.c_str(),
                    IN_CREATE | IN_MOVED_TO | IN_MODIFY | IN_DELETE | IN_DELETE_SELF | IN_ISDIR | IN_UNMOUNT);
            if (wd < 0) {
                inotify_watch_logger->error("inotify_add_watch failed, errno {}", errno);
                continue;
            }
            watches.emplace(wd, path);
        }
        return true;
    }

    template <typename Settings>
    void watch_events(Settings settings, std::set<std::string>& all,
                      threadsafe_queue<bdw_http::AlertReport>& alert_queue,
                      int stop_fd, int reload_fd,
                      bdw_runtime::CollectorStartup::Check *startup = nullptr) {
        static bdw_queue::AlertEnqueuer enqueuer("RealTimeFileWatching");
        std::map<int, std::string> watches;
        alignas(struct inotify_event) char buf[BUF_LEN];
        const int fd = ::inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
        if (fd < 0) {
            inotify_watch_logger->error("inotify_init failed, errno {}", errno);
            return;
        }
        struct WatchFd {
            int fd;
            ~WatchFd() { ::close(fd); }
        } watch_fd{fd};

        {
            const auto initial = settings();
            if (!refresh_watches(fd, stop_fd, initial->file_watch_list, watches)) return;
            if (startup) {
                // A partially installed set must not acknowledge a managed start.
                if (watches.size() != initial->file_watch_list.size()) return;
                startup->initialized();
            }
        }
        pollfd fds[] = {{stop_fd, POLLIN, 0}, {reload_fd, POLLIN, 0}, {fd, POLLIN, 0}};
        for (;;) {
            if (::poll(fds, 3, -1) < 0) {
                if (errno == EINTR) continue;
                return;
            }
            if (fds[0].revents != 0) return;
            if (fds[1].revents != 0) {
                std::uint64_t count;
                if (::read(reload_fd, &count, sizeof(count)) != sizeof(count)) {
                    if (errno == EINTR || errno == EAGAIN) continue;
                    return;
                }
                if (!refresh_watches(fd, stop_fd, settings()->file_watch_list, watches)) return;
            }
            if (fds[2].revents == 0) continue;
            if (fds[2].revents != POLLIN) return;

            const ssize_t bytes = ::read(fd, buf, sizeof(buf));
            if (bytes < 0 && (errno == EAGAIN || errno == EINTR)) continue;
            if (bytes <= 0) {
                inotify_watch_logger->warn("inotify read failed");
                return;
            }
            for (char* p = buf; p < buf + bytes;) {
                if (bdw_runtime::wait_for_stop(stop_fd, 0)) return;
                auto* event = reinterpret_cast<struct inotify_event*>(p);
                p += sizeof(struct inotify_event) + event->len;
                if (event->mask & IN_IGNORED) {
                    watches.erase(event->wd);
                    continue;
                }
                const auto found = watches.find(event->wd);
                if (found == watches.end() || event->len == 0) continue;
                const auto snapshot = settings();
                if (snapshot->file_watch_list.count(found->second) == 0) continue;
                submit_inotify_alert(event, found->second, snapshot->file_check_extension,
                                     all, alert_queue, enqueuer, *inotify_watch_logger, common_func::now());
            }
        }
    }

    void inofify_folder_until_stopped(std::unordered_set<std::string> folder_list,
                                      std::set<std::string> &all,
                                      threadsafe_queue<bdw_http::AlertReport> &alert_queue,
                                      std::unordered_set<std::string> &extensions,
                                      int stop_fd) {
        struct FixedSettings {
            const std::unordered_set<std::string>& file_watch_list;
            const std::unordered_set<std::string>& file_check_extension;
        } fixed{folder_list, extensions};
        watch_events([&fixed] { return &fixed; }, all, alert_queue, stop_fd, -1);
    }

    void inofify_folder(std::unordered_set<std::string> folder_list,
                        std::set<std::string> &all,
                        threadsafe_queue<bdw_http::AlertReport> &alert_queue,
                        std::unordered_set<std::string> &extensions) {
        inofify_folder_until_stopped(std::move(folder_list), all, alert_queue, extensions, -1);
    }
}
#endif //BDW_HTTP_INOTIFY_WATCH_H
