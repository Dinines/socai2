//
// Created by lychee on 25-3-18.
//

#ifndef BDW_HTTP_FILE_CHECK_H
#define BDW_HTTP_FILE_CHECK_H
#include "../sys/lazy_logger.h"
#include <iostream>
#include <thread>
#include <chrono>
#include <fstream>
#include <unordered_set>
#include "spdlog/sinks/rotating_file_sink.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "spdlog/spdlog.h"
#include "md5.h"
#include "re2match.h"
#include "http_stru.h"
#include <signal.h>
#include <unistd.h>     /* Prototypes for many system calls */
#include "nlohmann/json.hpp"
#include "thread_queue.h"
#include "alert_enqueue.h"
namespace file_ioc_detect{
    inline constexpr bdw_log::LazyLogger file_ioc_logger{[]() -> bdw_log::LoggerPtr& {
        static auto instance = spdlog::rotating_logger_mt("file_ioc_logger", "logs/file_ioc_logger.log", 1048576 * 20, 3);
        return instance;
    }};

    class FileDetection {
    private:
//        boost::shared_mutex lock_config;

//      int freq_;

    public:

        int count = 0;



        FileDetection() {

        }

//        bool init(const std::string& client_rules_config) {
//
//            _bdw_config.load_client_rules_config();
//            return true;
//
//        }


        static bool detect_file_name_with_ioc_path(std::vector<bdw_http::AlertReport> &alert_vec,
                                                   const re2match::file_ioc &ioc) {
            std::string file_path, name, md5;
            std::string full_path = ioc.full_path + "/" + ioc.file_name;
            auto _file_entry = std::filesystem::directory_entry{full_path};

            if (_file_entry.exists() and _file_entry.is_regular_file()) {

                if (ioc.md5.size() == 0) {
                    bdw_http::AlertReport report;

                    char md5_str[MD5_STR_LEN + 1] = {0};
                    auto ret = md::Compute_file_md5(std::filesystem::absolute(_file_entry).c_str(), md5_str);
                    if (0 == ret) {

                        md5 = md5_str;


                    }
                    report.ioc_rules_match=(2);

//            report.detection_category(bdw::AlertCategory::IOC_Path_Name);
                    report.alert_level=("compromised");
//                    alert.detection_mode = 2;
                    generate_file_ioc_alert(report, ioc.full_path, ioc.file_name, md5);
                    alert_vec.emplace_back(report);
                    file_ioc_logger->warn("get  name path alert form ioc {} {} {}, alert {} {} {}", ioc.file_name,
                                 ioc.full_path, ioc.md5,
                                 report.file_name.value_or("empty"), report.folder_path.value_or("empty"), report.md5.value_or("empty"));
                    return true;
                }
                if (ioc.md5.size() != 0) {

                    char md5_str[MD5_STR_LEN + 1] = {0};

                    auto ret = md::Compute_file_md5(std::filesystem::absolute(_file_entry).c_str(), md5_str);
                    if (0 == ret) {
                        if (strcmp(md5_str, ioc.md5.c_str()) == 0) {
                            bdw_http::AlertReport report;

                            md5 = std::move(md5_str);
                            generate_file_ioc_alert(report, ioc.full_path, ioc.file_name, md5);
                            report.ioc_rules_match=(4);

//            report.detection_category(bdw::AlertCategory::IOC_Path_Name_MD5);

                            alert_vec.emplace_back(report);
                            file_ioc_logger->warn("get  name path with md5 alert form ioc {} {} {}, alert {} {} {}",
                                         ioc.file_name, ioc.full_path, ioc.md5,
                                         report.file_name.value_or("empty"), report.folder_path.value_or("empty"), report.md5.value_or("empty"));
                            return true;
                        }
                    }

                }
            }
            return false;
        }


        static bool detect_file_name_with_check_path(std::vector<bdw_http::AlertReport> &alert_vec,
                                                     const re2match::file_ioc &ioc,
                                                     const std::vector<std::string> &prefixes) {
            std::string file_path, name, md5;

            for (const auto &path : prefixes) {
                std::string full_path = path + "/" + ioc.file_name;
                auto _file_entry = std::filesystem::directory_entry{full_path};
                if (_file_entry.exists() and _file_entry.is_regular_file()) {
                    file_path = path;
                    //file exist
                    if (ioc.md5.size() == 0) {
                        bdw_http::AlertReport report;
                        char md5_str[MD5_STR_LEN + 1] = {0};
                        auto ret = md::Compute_file_md5(std::filesystem::absolute(_file_entry).c_str(), md5_str);
                        if (0 == ret) {

                            md5 = md5_str;


                        }
                        report.ioc_rules_match=(1);
                        generate_file_ioc_alert(report, file_path, ioc.file_name, md5);
                        alert_vec.emplace_back(report);
                        file_ioc_logger->warn("get only name alert form ioc {} {} {}, alert {} {} {}", ioc.file_name,
                                     ioc.full_path, ioc.md5,
                                     report.file_name.value_or("empty"), report.folder_path.value_or("empty"), report.md5.value_or("empty"));
                        return true;
                    }
                    if (ioc.md5.size() != 0) {
                        char md5_str[MD5_STR_LEN + 1] = {0};

                        auto ret = md::Compute_file_md5(std::filesystem::absolute(_file_entry).c_str(), md5_str);
                        if (0 == ret) {
                            if (strcmp(md5_str, ioc.md5.c_str()) == 0) {
                                bdw_http::AlertReport report;
                                md5 = std::move(md5_str);
                                report.ioc_rules_match=(3);

                                generate_file_ioc_alert(report, file_path, ioc.file_name, md5);
                                alert_vec.emplace_back(report);
                                file_ioc_logger->warn("get  name with md5 alert form ioc {} {} {}, alert {} {} {}",
                                             ioc.file_name, ioc.full_path, ioc.md5,
                                             report.file_name.value_or("empty"), report.folder_path.value_or("empty"), report.md5.value_or("empty"));
                                return true;
                            }
                        }

                    }

                }else{
                    file_ioc_logger->info("cannot find file :{}", full_path);
                }
            }
            return false;
        }

        static bool generate_file_ioc_alert(bdw_http::AlertReport &alert, const std::string &file_path,
                                            const std::string &file_name, const std::string &md5) {
//            alert.category = 0;
            alert.timestamp=(common_func::now());
            alert.folder_path=(file_path);
            alert.file_name=(file_name);
            alert.md5=(md5);
            alert.detection_source=(bdw_http::DetectionSource::ScheduleFileCheck);
            alert.alert_template_category=(bdw_http::AlertTemplate::IOCsFile);
            alert.alert_level=("compromised");

            return true;

        }

        static bool detection_file_ioc(std::vector<bdw_http::AlertReport> &alert_vec) {

            const auto rules = re2match::instance().snapshot();
            file_ioc_logger->warn(" exec current version size{} ", rules->files.size());
            for (const auto &ioc : rules->files) {
                if (ioc.full_path.empty()) {
                    detect_file_name_with_check_path(alert_vec, ioc, rules->prefixes);
                } else {
                    detect_file_name_with_ioc_path(alert_vec, ioc);
                }
            }

            return true;
        }





    };

//    file_ioc_detect::FileDetection fileDetection;

    static void doFileDetectionTimer(union sigval sv) {
        static bdw_queue::AlertEnqueuer enqueuer("ScheduleFileCheck");


        auto info = static_cast<threadsafe_queue<bdw_http::AlertReport> *>(sv.sival_ptr);
        std::vector<bdw_http::AlertReport> alert;
//        std::string mq_name = ALERT_FIFO;
//        FifoClientForWrite pmsg{ALERT_FIFO};
        file_ioc_detect::FileDetection::detection_file_ioc(alert);

        for (auto &u: alert) {
            if(info == nullptr){
                file_ioc_logger->error("queue error init");
            }else{
                enqueuer.submit(*info, std::move(u), *file_ioc_logger);

            }
        }


//        pmsg.close_mq();


//    info->uuid =
        file_ioc_logger->info("end doFileDetectionTimer done alert number: {}", alert.size());

        file_ioc_logger->flush();
    }

}
#endif //BDW_HTTP_FILE_CHECK_H
