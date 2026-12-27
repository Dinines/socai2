//
// Created by lychee on 25-3-5.
//

#ifndef BDW_CLE_FOLDER_H
#define BDW_CLE_FOLDER_H

#include "http_stru.h"
#include "periodic_status.hpp"
#include "../../ebpf/exec/collect_scope.hpp"
#include "host_info.h"
#include <cstdlib>
#include <filesystem>
#include <sys/stat.h>
#include <utility>
#include <vector>
#include <fstream>
#include "md5.h"
#include "sch_logger.h"
#include <string>

namespace http_folder {
    bool kernel_version_compare() {
        struct utsname system{};
        return ::uname(&system) == 0 && std::atoi(system.release) >= 4;
    }

    class system_info_query {
    public:
        system_info_query() {};

        system_info_query(system_info_query &other) {
            command_net_ls = other.command_net_ls;
            command_schedule_task_ls = other.command_schedule_task_ls;
            command_process_detail = other.command_process_detail;
            command_process_ls = other.command_process_ls;
            command_service_ls = other.command_service_ls;
            command_service_detail = other.command_service_detail;
//            logger = other.logger;

        }

        system_info_query(const std::unordered_set<std::string> &command_net_ls_s,
                          const std::unordered_set<std::string> &command_schedule_task_ls_s,
                          const std::unordered_set<std::string> &command_process_detail_s,
                          const std::unordered_set<std::string> &command_process_ls_s,
                          const std::unordered_set<std::string> &command_service_ls_s,
                          const std::unordered_set<std::string> &command_service_detail_s) {



            for (auto &u: command_net_ls_s) {

                command_net_ls.push_back(std::string(u));

            }

            for (auto &u: command_schedule_task_ls_s) {

                command_schedule_task_ls.push_back(std::string(u));

            }
            for (auto &u: command_process_detail_s) {

                command_process_detail.push_back(std::string(u));

            }
            for (auto &u: command_process_ls_s) {

                command_process_ls.push_back(std::string(u));

            }
            for (auto &u: command_service_ls_s) {

                command_service_ls.push_back(std::string(u));

            }
            for (auto &u: command_service_detail_s) {

                command_service_detail.push_back(std::string(u));

            }


            ebpf_flag = kernel_version_compare();
        }

        system_info_query(std::string config_file) : _config_file(config_file) {
            std::ifstream fin(_config_file);

            nlohmann::json _data = nlohmann::json::parse(fin);
            fin.close();
            try {
                auto task = _data["command_line_config"]["net_ls"];
                for (auto &u: task) {

                    command_net_ls.push_back(std::string(u));

//                std::cout << "\t file_watch_list: " << new_task.freq << " s,\t" << new_task.path << std::endl;
                }

            } catch (std::exception const &e) {
                sch_logger->error("load net_ls config failed and exit.  error {}", e.what());

//                exit(0);
            }
            try {
                auto task = _data["command_line_config"]["schedule_task_ls"];
                for (auto &u: task) {

                    command_schedule_task_ls.push_back(std::string(u));

//                std::cout << "\t file_watch_list: " << new_task.freq << " s,\t" << new_task.path << std::endl;
                }

            } catch (std::exception const &e) {
                sch_logger->error("load schedule_task_ls config failed and exit.  error {}", e.what());

                exit(0);
            }
            try {
                auto task = _data["command_line_config"]["process_detail"];
                for (auto &u: task) {

                    command_process_detail.push_back(std::string(u));

//                std::cout << "\t file_watch_list: " << new_task.freq << " s,\t" << new_task.path << std::endl;
                }

            } catch (std::exception const &e) {
                sch_logger->error("load schedule_task_ls config failed and exit.  error {}", e.what());

                exit(0);
            }
            try {
                auto task = _data["command_line_config"]["process_ls"];
                for (auto &u: task) {

                    command_process_ls.push_back(std::string(u));

//                std::cout << "\t file_watch_list: " << new_task.freq << " s,\t" << new_task.path << std::endl;
                }

            } catch (std::exception const &e) {
                sch_logger->error("load process_ls config failed and exit.  error {}", e.what());

                exit(0);
            }

            try {
                auto task = _data["command_line_config"]["service_ls"];
                for (auto &u: task) {

                    command_service_ls.push_back(std::string(u));

//                std::cout << "\t file_watch_list: " << new_task.freq << " s,\t" << new_task.path << std::endl;
                }

            } catch (std::exception const &e) {
                sch_logger->error("load service_ls config failed and exit.  error {}", e.what());

                exit(0);
            }
            try {
                auto task = _data["command_line_config"]["service_detail"];
                for (auto &u: task) {

                    command_service_detail.push_back(std::string(u));

//                std::cout << "\t file_watch_list: " << new_task.freq << " s,\t" << new_task.path << std::endl;
                }

            } catch (std::exception const &e) {
                sch_logger->error("load service_detail config failed and exit.  error {}", e.what());

                exit(0);
            }

            ebpf_flag = kernel_version_compare();
        }

        std::vector<std::string> command_net_ls;
        std::vector<std::string> command_schedule_task_ls;
        std::vector<std::string> command_process_detail;
        std::vector<std::string> command_process_ls;
        std::vector<std::string> command_service_ls;
        std::vector<std::string> command_service_detail;
        bool ebpf_flag = false;

//    bool task_service_info(scheduletask_to_emit &task, bdw_report::ServiceInfoResp &rep, std::string &agent_guid) {
//        std::string res_string;
//        for(auto u : command_service_detail){
//            res_string = res_string+exec_by_cpp(u, task.path);
//        }
//        rep.set_raw_info(res_string);
//        rep.set_uuid(task.uuid);
//        rep.set_agent_guid(agent_guid);
//        rep.set_code(0);
//        return true;
//    }
    private:
        // Only periodic inventory needs the command's final status. Keep the
        // original empty substitution and leave the shared executor untouched.
        static bool appendInventory(std::string command, std::string& output,
                                    std::size_t limit = std::string::npos) {
            if (command.find('\0') != std::string::npos) return false;
            const auto pos = command.find("%s");
            if (pos != std::string::npos) command.erase(pos, 2);
            if (!bdw_periodic::hasText(command)) return false;
            bdw_exec::CollectionScope scope(BDW_PERIODIC_SCOPE);
            return bdw_periodic::appendResult(::popen(command.c_str(), "r"), output, ::pclose, limit);
        }

    public:
        bool task_service_list_info(bdw_http::ServiceListInfoResp &rep) {
            std::string res_string;
            for (auto u: command_service_ls) {
                if (!appendInventory(u, res_string, bdw_periodic::serviceLimit)) {
                    rep.code = 3;
                    return false;
                }
                if (res_string.size() > 1000) {

                    break;
                }

            }
            rep.raw_info = std::move(res_string);

            rep.code = 0;
            return true;
        }

//    bool task_process_info(scheduletask_to_emit &task, bdw_report::ProcessInfoResp &rep, std::string &agent_guid) {
//        std::string res_string;
//        for(auto u : command_process_detail){
//            res_string = res_string+exec_by_cpp(u, task.path);
//        }
//        rep.set_raw_info(res_string);
//        rep.set_uuid(task.uuid);
//        rep.set_agent_guid(agent_guid);
//        rep.set_code(0);
//        return true;
//    }
        bool task_process_list_info(bdw_http::ProcessListInfoResp &rep) {
            std::string res_string;
            for (auto u: command_process_ls) {
                if (!appendInventory(u, res_string)) {
                    rep.code = 3;
                    return false;
                }
                if (res_string.size() > 1000) {
                    break;

                }
            }
            if (!bdw_periodic::hasText(res_string)) {
                rep.code = 3;
                return false;
            }
            rep.raw_info = std::move(res_string);
            rep.code = 0;

            return true;
        }

//        bool task_process_list_info(bdw_http::ProcessListInfoResp &rep) {
//            std::string res_string;
//            for(auto u : command_process_ls){
//                res_string = res_string+exec_by_cpp(u);
//            }
//            rep.raw_info = res_string;
////        rep.set_uuid(task.uuid);
//
//            return true;
//        }
        bool task_network_list_info(bdw_http::NetworkListInfoResp &rep) {
            std::string res_string;
            for (auto u: command_net_ls) {
                if (!appendInventory(u, res_string)) {
                    rep.code = 3;
                    return false;
                }
                if (res_string.size() > 1000) {
                    break;
                }
            }
            rep.raw_info = res_string;

            rep.code = 0;
            return true;
        }

        static bool concat_folder_schedule_list(std::string &folder, std::string &command) {
            command = "find " + folder + " -type f -exec md5sum {} \\; -exec ls -lh {} \\;";

            return true;
        }

        bool task_schedule_list_info(bdw_http::ScheduleTaskListInfoResp &rep, std::string schedule_folder) {
            std::string res_string;
            for (auto u: command_schedule_task_ls) {
                if (!appendInventory(u, res_string)) {
                    rep.code = 3;
                    return false;
                }
            }
            // A missing optional startup directory is normal on some distributions.
            std::error_code error;
            if (!schedule_folder.empty() && std::filesystem::exists(schedule_folder, error)) {
                std::string command;
                concat_folder_schedule_list(schedule_folder, command);
                if (!appendInventory(command, res_string)) {
                    rep.code = 3;
                    return false;
                }
            } else if (error) {
                rep.code = 3;
                return false;
            }
            rep.raw_info = res_string;

            rep.code = 0;
            return true;
        }

        bool task_ip_config_traffic(std::string &name, int64_t &rx, int64_t &tx) {
            std::ifstream fin("/proc/net/dev");
            return bdw_host::read_traffic(fin, name, rx, tx);
        }

    private:
        std::string _config_file;

    };

    bdw_http::FileType getFileType(std::filesystem::directory_entry &entry) {
        switch (entry.status().type()) {
            case std::filesystem::file_type::not_found:
                return bdw_http::FileType::Not_found;
                break;
            case std::filesystem::file_type::regular:
                return bdw_http::FileType::Regular;
                break;
            case std::filesystem::file_type::none:
                return bdw_http::FileType::None;
                break;
            case std::filesystem::file_type::directory:
                return bdw_http::FileType::Directory;
                break;
            case std::filesystem::file_type::symlink:
                return bdw_http::FileType::Symlink;
                break;
            case std::filesystem::file_type::block:
                return bdw_http::FileType::Block;
                break;
            case std::filesystem::file_type::character:
                return bdw_http::FileType::Character;
                break;
            case std::filesystem::file_type::fifo:
                return bdw_http::FileType::Fifo;
                break;
            case std::filesystem::file_type::socket:
                return bdw_http::FileType::Socket;
                break;
            default:
                return bdw_http::FileType::Unknown_f;
                break;

        }
    }

    enum class FolderDetailStatus { Complete, Unavailable, LimitExceeded };

    struct FolderEntrySnapshot {
        std::filesystem::path path;
        struct stat before{};

        bool unchanged() const {
            struct stat after{};
            return ::stat(path.c_str(), &after) == 0 &&
                   after.st_dev == before.st_dev && after.st_ino == before.st_ino &&
                   after.st_mtim.tv_sec == before.st_mtim.tv_sec &&
                   after.st_mtim.tv_nsec == before.st_mtim.tv_nsec &&
                   after.st_ctim.tv_sec == before.st_ctim.tv_sec &&
                   after.st_ctim.tv_nsec == before.st_ctim.tv_nsec;
        }
    };

    FolderDetailStatus collectFolderDetail(bdw_http::FolderInfoResp &resp, const std::string &path) {
        namespace fs = std::filesystem;
        resp.info.clear();
        std::vector<bdw_http::FileInfo> files;
        std::vector<FolderEntrySnapshot> snapshots;
        FolderEntrySnapshot root{path};
        if (::stat(path.c_str(), &root.before) != 0 || !S_ISDIR(root.before.st_mode)) {
            return FolderDetailStatus::Unavailable;
        }
        snapshots.push_back(std::move(root));

        auto result = FolderDetailStatus::Complete;
        try {
            const auto options = fs::directory_options::follow_directory_symlink;
            std::size_t count = 0;
            for (const auto &entry : fs::recursive_directory_iterator(path, options)) {
                if (++count > 2000) {
                    result = FolderDetailStatus::LimitExceeded;
                    break;
                }

                const auto &name = entry.path();
                const auto link = fs::symlink_status(name);
                if (!fs::exists(link)) {
                    return FolderDetailStatus::Unavailable;
                }
                const bool is_link = fs::is_symlink(link);
                const auto target = is_link ? fs::status(name) : link;
                if (!fs::exists(target)) {
                    continue; // A dangling link was skipped by the original scan.
                }

                if (fs::is_directory(target) || fs::is_regular_file(target)) {
                    FolderEntrySnapshot snapshot{name};
                    if (::stat(name.c_str(), &snapshot.before) != 0) {
                        return FolderDetailStatus::Unavailable;
                    }
                    snapshots.push_back(std::move(snapshot));
                }
                if (!is_link && !fs::is_regular_file(target)) {
                    continue;
                }

                bdw_http::FileInfo info;
                info.file_name = name.filename();
                info.file_path = name.parent_path();
                if (fs::is_regular_file(target)) {
                    char digest[MD5_STR_LEN + 1]{};
                    if (md::Compute_file_md5(name.c_str(), digest) != 0) {
                        return FolderDetailStatus::Unavailable;
                    }
                    info.md5 = digest;
                }
                files.push_back(std::move(info));
            }
        } catch (const fs::filesystem_error &) {
            return FolderDetailStatus::Unavailable;
        }

        // An open iterator can outlive a renamed directory or a removed file.
        for (const auto &snapshot : snapshots) {
            if (!snapshot.unchanged()) {
                return FolderDetailStatus::Unavailable;
            }
        }
        resp.info = std::move(files);
        return result;
    }

    bool getFolderDetail(bdw_http::FolderInfoResp &resp, std::string &path) {
        return collectFolderDetail(resp, path) == FolderDetailStatus::Complete;
    }

};
#endif //BDW_CLE_FOLDER_H
