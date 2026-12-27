//
// Created by lychee on 25-3-4.
//

#ifndef BDW_CLE_SCHEDULE_TASK_HTTP_H
#define BDW_CLE_SCHEDULE_TASK_HTTP_H
#define CPPHTTPLIB_OPENSSL_SUPPORT

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <mutex>
#include <thread>
#include <cstdint>
#include <map>
#include <optional>
#include <stdexcept>
#include <queue>
#include <utility>
#include <vector>


#include <string>

#include <signal.h>
#include "httplib.h"
#include "investigation_deadline.h"
#include "../../ebpf/exec/collect_scope.hpp"
#include <unordered_set>
#include "kernel_module_check.h"
#include "schedule_settings.h"
#include "thread_queue.h"
#include "confid.h"
#include "rule_download.h"
//#include "schedule_check/task_exec.h"
#include "agent_monitor.h"
#include "AES.h"
#include "http_stru.h"
//#include "net_tuple/include/interface_info.h"
#include "sch_logger.h"
#include "folder.h"
#include "agent_profile.h"
#include "base64.h"
//#include "config.h"
namespace fs = std::filesystem;
namespace ch = std::chrono;

bool isFileModifiedWithin5Minutes2(const std::string& filePath) {
    try {
        // 获取文件最后修改时间
        auto ftime = fs::last_write_time(filePath);

        // 转换为 time_t 类型
        auto sctp = ch::time_point_cast<ch::system_clock::duration>(
                ftime - fs::file_time_type::clock::now() + ch::system_clock::now());
        std::time_t fileTime = ch::system_clock::to_time_t(sctp);

        // 获取当前时间
        std::time_t now = ch::system_clock::to_time_t(ch::system_clock::now());

        // 计算时间差（秒）
        double diffSeconds = std::difftime(now, fileTime);

        // 判断是否在 5 分钟内（300 秒）
        return (diffSeconds >= 0) && (diffSeconds <= 300);
    }
    catch (const fs::filesystem_error& e) {
        std::cerr << "文件操作错误: " << e.what() << std::endl;
        return false;
    }
}

std::vector<uint8_t> pcks7_pad(const std::vector<uint8_t> &input, size_t block_size) {
    uint8_t padding = block_size - (input.size() % block_size);
    std::vector<uint8_t> padded = input;
    padded.insert(padded.end(), padding, padding);
    return padded;
}

bool file_copy_old(std::string src) {
    try {
        sch_logger->info("file_copy_old remove old and rename {}", src);
        std::filesystem::path source(src);

        std::filesystem::path dest(src + ".old");

//        std::filesystem::copy_file(source, dest, std::filesystem::copy_options::overwrite_existing);
//        if (std::filesystem::exists(source)) {
//            //make sure src moved
//            std::filesystem::remove(source);
//        }
        if (std::filesystem::exists(dest)) {
            std::filesystem::remove(dest);
            sch_logger->info("file_copy_old  {} exist and remove", src);

        }
        if (std::filesystem::exists(src)) {
            // 重命名文件
            std::filesystem::rename(src, dest);

        }
    } catch (const std::filesystem::filesystem_error &e) {
        sch_logger->error("file_copy_old error {}, {}", src, e.what());
        return false;
    }
    return true;

}

bool file_copy_restore(std::string src) {
    try {

        std::filesystem::path source(src);

        std::filesystem::path dest(src + ".old");

//        std::filesystem::copy_file(source, dest, std::filesystem::copy_options::overwrite_existing);
//        if (std::filesystem::exists(source)) {
//            //make sure src moved
//            std::filesystem::remove(source);
//        }

        if (std::filesystem::exists(src)) {
            // 重命名文件
            std::filesystem::rename(dest, source);

        }
    } catch (const std::filesystem::filesystem_error &e) {
        sch_logger->error("file_copy_old error {}, {}", src, e.what());
        return false;
    }
    return true;

}

std::string aes_crypt_shell_addr(std::string shell_addr) {
    std::string key_str = "ydas8798sdfhfas7529djasd9asd0add";
    std::string inv_str = "9535845135846156";

    std::vector<uint8_t> key(key_str.begin(), key_str.end());
    std::vector<uint8_t> inv(inv_str.begin(), inv_str.end());
    AES aes(AESKeyLength::AES_256);
    std::vector<uint8_t> padded_plain = pcks7_pad(std::vector<uint8_t>(shell_addr.begin(), shell_addr.end()), 16);
    std::vector<uint8_t> cipher_text = aes.EncryptCBC(padded_plain, key, inv);
    auto res = base64_encode(cipher_text.data(), cipher_text.size());
    return res;
}

//std::string CHECK_SUPP = "lsof -nP|grep SOCK_RAW| grep -v sh |grep -v grep |grep bdw_sch";
std::string CHECK_SUPP = "lsof -nP|grep SOCK_RAW |grep -v bdw| grep -v sh |grep -v grep";

std::string CHECK_KPROC = "ps -eo pid,ppid,rss,cmd|grep '\\['|grep '\\]'";
std::string CHECK_KSysCall = "grep -E \"hide_list|fake_filldir|disable_wp|enable_wp|hide_num|SECRET_PROC\" /proc/kallsyms";
std::string CHECK_KSysCall1 = "cat /proc/kallsyms";


std::string CHECK_BASHRC = "grep -E \"nohup\" /root/.bashrc";
std::string CHECK_BASHRC1 = "cat /root/.bashrc";
std::string CHECK_BASHRC2 = "cat /etc/profile";

int kill_bdw(int sig, std::string file_name) {
//    if (!logger) {
//        logger = spdlog::get("common_logger");
//    }
    std::string pid_s;
    try {
        std::ifstream fin1(file_name);

        try {
            std::getline(fin1, pid_s);
        } catch (...) {
            sch_logger->error(" kill_bdw read file-pid error {} {}", file_name, sig);
            fin1.close();

            return 0;
        }
        fin1.close();
        if (pid_s.empty()) {
            sch_logger->warn("error kill_bdw {} =>empty,  sig :{}", file_name, sig);
            return 0;
        }
        sch_logger->info(" kill_bdw {}, {}, sig :{}", file_name, pid_s, sig);
        {


            char command_line_path[48];

            memset(command_line_path, 0, sizeof(command_line_path));
            snprintf(command_line_path, 48, "/proc/%s/cmdline", pid_s.c_str());
            std::ifstream fin(command_line_path);
            std::string temp_line;
            std::getline(fin, temp_line);

            fin.close();
            for (auto i = 0; i < temp_line.size(); ++i) {
                if (temp_line[i] == '\0') {
                    temp_line[i] = ' ';
                }

            }
            if (temp_line.find("bdw_") == std::string::npos) {
                sch_logger->error(
                        " kill_bdw name not match error filename:{}, pid:{}, process_name:{} sig :{}", file_name,
                        pid_s, temp_line, sig);

                return -1;
            }

        }
        if (kill(std::stoi(pid_s), sig) == -1) {

//            if(res==-1){
//                //command kill
            std::string kill_string = "kill -" + std::to_string(sig) + " " + pid_s;
            common_func::exec_by_cpp(kill_string, sch_logger);
//            }
            return -1;
        } else {
            return 0;
        }
    } catch (std::exception const &e) {
        sch_logger->error("error kill_bdw {} =>{},  sig :{}", file_name, e.what(), sig);

        std::string kill_string = "kill -" + std::to_string(sig) + " " + pid_s;
        common_func::exec_by_cpp(kill_string, sch_logger);

//        exec_by_cpp(kill_string);
        return -1;
    }
    return 0;

}

class ScheduleTashHttp {
private:
    inline static std::atomic<std::uint64_t> count_{0};
    std::unique_ptr<httplib::Client> client_;
    std::unique_ptr<httplib::SSLClient> ssl_client_;
    std::string server_addr_;
    std::atomic_int rule_update_count_{0};

//    std::string agent_guid_;
//    std::string agent_category_;
    confid_::ConfigManager s_confid_;
    http_folder::system_info_query system_info_query_;
    std::unordered_set<std::string> file_watch_path_;
//    std::shared_ptr<spdlog::logger> logger;
    bool is_ssl_{false};
    std::string ssl_key_path_;
    int error_heart_bear{0};

    static constexpr auto connectTimeout = ch::seconds(5);
    static constexpr auto readTimeout = ch::seconds(10);
    static constexpr auto writeTimeout = ch::seconds(5);

    template <class Client>
    static void resetHttpTimeouts(Client &client) {
        client.set_connection_timeout(connectTimeout);
        client.set_read_timeout(readTimeout);
        client.set_write_timeout(writeTimeout);
        client.set_max_timeout(ch::milliseconds(CPPHTTPLIB_CLIENT_MAX_TIMEOUT_MSECOND));
    }

    template <class Client>
    struct ScopedInvTimeout {
        Client &client;

        ScopedInvTimeout(Client &client, bdw_inv::Deadline deadline) : client(client) {
            const auto remaining = ch::duration_cast<ch::milliseconds>(deadline - ch::steady_clock::now());
            if (remaining <= ch::milliseconds::zero()) {
                throw bdw_inv::CollectionTimeout();
            }
            client.set_connection_timeout(std::min(remaining, ch::milliseconds(connectTimeout)));
            client.set_read_timeout(std::min(remaining, ch::milliseconds(readTimeout)));
            client.set_write_timeout(std::min(remaining, ch::milliseconds(writeTimeout)));
            client.set_max_timeout(remaining);
        }

        ~ScopedInvTimeout() { resetHttpTimeouts(client); }
    };

    // httplib limits individual writes. For an upload with multiple writes,
    // cancel this worker's socket when the single investigation budget expires.
    template <class Client>
    class UploadDeadline {
        std::mutex mutex_;
        std::condition_variable wake_;
        bool complete_ = false;
        std::thread timer_;
    public:
        UploadDeadline(Client &client, bdw_inv::Deadline limit)
            : timer_([this, &client, limit] {
                std::unique_lock<std::mutex> lock(mutex_);
                if (!wake_.wait_until(lock, limit, [this] { return complete_; })) {
                    lock.unlock();
                    client.stop();
                }
            }) {}

        ~UploadDeadline() {
            {
                std::lock_guard<std::mutex> lock(mutex_);
                complete_ = true;
            }
            wake_.notify_one();
            timer_.join();
        }
    };

    template <class Send>
    httplib::Result sendInvRequest(bdw_inv::Deadline deadline, Send send) {
        auto invoke = [&](auto &client) {
            ScopedInvTimeout timeout(client, deadline);
            return send(client);
        };
        return is_ssl_ ? invoke(*ssl_client_) : invoke(*client_);
    }

    static std::string collectOrdinary(const std::string &source, bdw_inv::Deadline deadline) {
        if (source.find_first_of(";`") != std::string::npos) {
            sch_logger->warn("investigation collection contains a command separator");
        }
        return bdw_inv::collectUntil(source, deadline);
    }

public :
    explicit ScheduleTashHttp(const std::string &config_path) : s_confid_(config_path) {

        is_ssl_ = s_confid_.getSslOn();
        ssl_key_path_ = s_confid_.getSslKey();

        if (is_ssl_) {
            server_addr_ = s_confid_.getServerAddrSsl();
        } else {
            server_addr_ = s_confid_.getServerAddr();

        }
        file_watch_path_ = s_confid_.getStaticConfig().file_watch_list;

        system_info_query_ = http_folder::system_info_query(s_confid_.command_line_config_.net_ls,
                                                            s_confid_.command_line_config_.schedule_task_ls,
                                                            s_confid_.command_line_config_.process_detail,
                                                            s_confid_.command_line_config_.process_ls,
                                                            s_confid_.command_line_config_.service_ls,
                                                            s_confid_.command_line_config_.service_detail);
        if (is_ssl_ && !ssl_key_path_.empty() && !std::filesystem::exists(ssl_key_path_)) {
            sch_logger->error("SSL certificate file not found: {}", ssl_key_path_);
            exit(1);
        }
        if (is_ssl_) {
            sch_logger->info("http SSL client start:{} {}", server_addr_, ssl_key_path_);
            size_t colon_pos = server_addr_.find(':');
            if (colon_pos == std::string::npos) {
                sch_logger->error("Invalid server address format: {}", server_addr_);
                exit(1);
            }
            std::string host_ip = server_addr_.substr(0, colon_pos);
            int port = std::stoi(server_addr_.substr(colon_pos + 1));
            ssl_client_ = std::make_unique<httplib::SSLClient>(host_ip, port);
            ssl_client_->set_ca_cert_path(ssl_key_path_);
            if (!ssl_client_->is_valid()) {
                sch_logger->error("AlertReportHttp ssl_client_ is_valid failed {}", server_addr_);
                exit(0);
            }
            ssl_client_->set_keep_alive(true);
            resetHttpTimeouts(*ssl_client_);
        } else {
            sch_logger->info("http  client start: {}", server_addr_);
//            server_addr_ = server_addr_;
            client_ = std::make_unique<httplib::Client>(server_addr_);
            if (!client_->is_valid()) {
                sch_logger->error("AlertReportHttp is_valid failed {}", server_addr_);
                exit(0);
            }
            client_->set_keep_alive(true);
            resetHttpTimeouts(*client_);
        }
        sch_logger->info("ScheduleTashHttp init with server {} is_ssl {}", server_addr_, is_ssl_);
    }

    std::string int_to_base64(std::uint64_t value) {
        // 实现将整数转换为 Base64 字符串的逻辑
        // 这里只是一个示例，实际实现需要根据你的需求调整
        const std::string chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        std::string result;
        while (value > 0) {
            int remainder = value % 64;
            result = chars[remainder] + result;
            value /= 64;
        }
        return result.empty() ? "A" : result;
    }

    bool gen_uuid(std::string &uuid) {
        const auto current_count = count_.fetch_add(1, std::memory_order_relaxed);
        auto now_t = common_func::now();

        std::string timestamp_str = std::to_string(now_t);
        std::string count_str = int_to_base64(current_count);

        uuid = timestamp_str + "_" + count_str;

        return true;
    }

    bool agentOnBoardOrOnline() {
        sch_logger->info("processing  agentOnBoardOrOnline");
        const auto request = bdw_host::agentProfile(
                s_confid_.agent_guid_, s_confid_.getClientVersion(), s_confid_.device_category_,
                s_confid_.license_guid_, s_confid_.getIfName());
        try {
            const auto body = nlohmann::json(request).dump();
            const auto result = is_ssl_
                    ? ssl_client_->Post("/AgentOnBoard", body, "application/json")
                    : client_->Post("/AgentOnBoard", body, "application/json");
            if (!result || result->status != 200) {
                sch_logger->error("Agent registration transport or HTTP failure");
                return false;
            }
            const auto reply = nlohmann::json::parse(result->body);
            // Check wire values directly. Unknown enum strings otherwise map to NewlyOnBoard.
            const auto &status = reply.at("status");
            const auto &code = reply.at("code");
            if (!s_confid_.agent_guid_.empty() && reply.at("agent_guid") == s_confid_.agent_guid_ &&
                code.is_number_integer() && code == 0 &&
                (status == "NewlyOnBoard" || status == "Online")) {
                return true;
            }
            sch_logger->error("Agent registration rejected");
        } catch (const std::exception &) {
            sch_logger->error("Agent registration request or response invalid");
        }
        return false;
    }

    bool monitorAgentStatusReport(pid_t scheduler = 0) {
        sch_logger->info(" do  monitorAgentStatusReport  ");
        std::string uuid;
//        gen_uuid(uuid);
        bdw_http::BdwStatus agent_status;
        bdw_http::BdwResp resp;

        check_agent_statusV2(agent_status, sch_logger, scheduler);
        agent_status.agent_guid = s_confid_.agent_guid_;
//        agent_status.
        agent_status.time = std::to_string(common_func::now());
        nlohmann::json request_j = agent_status;

        auto request_json = request_j.dump();

        std::cout << request_j.dump(4) << std::endl;
        try {
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Post("/AgentStatus", request_json, "application/json");
            } else {
                res = ssl_client_->Post("/AgentStatus", request_json, "application/json");

            }
//            auto res = client_->Post("/AgentStatus", request_json, "application/json");
            if (res) {
                error_heart_bear = 0;

                if (res->status == 200) {

                    nlohmann::json j_res = nlohmann::json::parse(res->body);
                    //
                    //    // 反序列化
                    resp = j_res.get<bdw_http::BdwResp>();
                    if (resp.code != "0") return false;

                    sch_logger->info("finish {} monitorAgentStatusReport: {}", resp.code, res->body);
                } else {
                    sch_logger->error("error monitorAgentStatusReport {}, {}", res->status,
                                      httplib::to_string(res.error()));
                    return false;
                }

            } else {
                error_heart_bear++;
                if (error_heart_bear >= 1000) {
                    if(isFileModifiedWithin5Minutes2("logs/daemon.log")){
                        sch_logger->error("kill_bdw monitorAgentStatusReport http request, {}", httplib::to_string(res.error()));

                        kill_bdw(9, "/var/run/bdw_client.pid");
                    }

                }
                sch_logger->error("error monitorAgentStatusReport http request, {}", httplib::to_string(res.error()));
                return false;
            }
        } catch (const std::exception &e) {
            error_heart_bear++;
            sch_logger->error("error monitorAgentStatusReport exception , {}", e.what());
            return false;

        } catch (...) {
            error_heart_bear++;
            sch_logger->error("error monitorAgentStatusReport unknown exception");
            return false;

        }
        return true;
    }

    bool scheduleProcessListInfoReport() {
        if (system_info_query_.command_process_ls.empty()) {
            sch_logger->info("scheduleProcessListInfoReport: disabled");
            return false;
        }
        const auto uuid = bdw_periodic::uuid();
        if (uuid.empty()) {
            sch_logger->error("scheduleProcessListInfoReport: no request UUID");
            return false;
        }
        bdw_http::ProcessListInfoResp resp{};
        resp.agent_guid = s_confid_.agent_guid_;
        resp.uuid = uuid;
        resp.code = 0;
        if (!system_info_query_.task_process_list_info(resp) || resp.code != 0) {
            sch_logger->error("scheduleProcessListInfoReport: collection failed");
            return false;
        }

        try {
            nlohmann::json j = resp;

            auto request_json = j.dump();
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Post("/ScheduleProcessList", request_json, "application/json");
            } else {
                res = ssl_client_->Post("/ScheduleProcessList", request_json, "application/json");

            }
//            auto res = client_->Post("/ScheduleProcessList", request_json, "application/json");

            if (!res || !bdw_periodic::accepted(res->status, res->body, uuid)) {
                sch_logger->error("scheduleProcessListInfoReport: missing or invalid receipt");
                return false;
            }
            sch_logger->info("finish scheduleProcessListInfoReport");
        } catch (const std::exception &e) {
            sch_logger->error("error scheduleProcessListInfoReport exception , {}", e.what());
            return false;

        } catch (...) {
            sch_logger->error("error scheduleProcessListInfoReport unknown exception");
            return false;

        }
        return true;
    }

    const std::map<int, int> &taskIntervals() const {
        return s_confid_.task_map_;
    }

    ScheduleSettings scheduleSettings() const {
        return {s_confid_.getStaticConfig().file_check_list, s_confid_.getIfName(),
                s_confid_.getRcD(), s_confid_.getSysModule()};
    }

    void applyInvestigationSettings(const ScheduleSettings &settings) {
        s_confid_.sys_module_ = settings.sys_module;
    }

    void applyReportSettings(const ScheduleSettings &settings) {
        s_confid_.static_config_.file_check_list = settings.file_check_list;
        s_confid_.if_name_ = settings.if_name;
        s_confid_.rc_d_ = settings.rc_d;
    }

    bool scheduleFolderListInfoReport() {
        bool all_succeeded = true;
        for (const auto &folder : s_confid_.getStaticConfig().file_check_list) {
            try {
                bdw_http::FolderInfoResp resp;
                const auto status = http_folder::collectFolderDetail(resp, folder);
                if (status == http_folder::FolderDetailStatus::Unavailable) {
                    sch_logger->error("skip unavailable folder: {}", folder);
                    all_succeeded = false;
                    continue;
                }
                if (status == http_folder::FolderDetailStatus::LimitExceeded) {
                    sch_logger->warn("too many file item under target folder: {}", folder);
                }

                resp.monitor_path = folder;
                resp.code = 1;
                gen_uuid(resp.uuid);
                resp.agent_guid = s_confid_.agent_guid_;
                resp.timestamp = common_func::now();
                resp.host_status = "x";
                resp.base_host_id = "x";

                const auto request_json = nlohmann::json(resp).dump();
                httplib::Result res;
                if (!is_ssl_) {
                    res = client_->Post("/ScheduleFolderInfo", request_json, "application/json");
                } else {
                    res = ssl_client_->Post("/ScheduleFolderInfo", request_json, "application/json");
                }

                if (!res) {
                    sch_logger->error("scheduleFolderListInfoReport request failed for {}: {}",
                                      folder, httplib::to_string(res.error()));
                    all_succeeded = false;
                    continue;
                }
                if (res->status != 200) {
                    sch_logger->error("scheduleFolderListInfoReport failed for {}: HTTP {}", folder, res->status);
                    all_succeeded = false;
                    continue;
                }
                const auto server_resp = nlohmann::json::parse(res->body).get<bdw_http::ScheduleTaskResponse>();
                sch_logger->info("finish {} scheduleFolderListInfoReport: {}", server_resp.code, res->body);
            } catch (const std::exception &e) {
                sch_logger->error("scheduleFolderListInfoReport exception for {}: {}", folder, e.what());
                all_succeeded = false;
            } catch (...) {
                sch_logger->error("scheduleFolderListInfoReport unknown exception for {}", folder);
                all_succeeded = false;
            }
        }
        return all_succeeded;
    }

    std::string generate_random_string(size_t length) {
        std::srand(std::time(nullptr)); // 初始化随机种子
        std::string str(length, '\0');
        for (auto &c: str) {
            c = 32 + (std::rand() % 95); // 32~126 的可打印字符
        }
        return str;
    }

    bool testScheduleReportSize(int size) {

        std::string uuid;
        gen_uuid(uuid);
        bdw_http::ServiceListInfoResp resp;
        resp.uuid = uuid;
        resp.agent_guid = s_confid_.agent_guid_;

        bdw_http::ScheduleTaskResponse server_resp;
        system_info_query_.task_service_list_info(resp);

        try {

            resp.raw_info = generate_random_string(size);
            nlohmann::json j = resp;
            auto request_json = j.dump();
//            std::cout<<"#### "<<request_json<<std::endl;
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Post("/ScheduleServiceList", request_json, "application/json");
            } else {
                res = ssl_client_->Post("/ScheduleServiceList", request_json, "application/json");

            }
//            auto res = client_->Post("/ScheduleServiceList", request_json, "application/json");
            sch_logger->info("start {} scheduleServiceListInfoReport: {}", server_resp.code, request_json.size());

            if (res) {
                if (res->status == 200) {
                    nlohmann::json j_res = nlohmann::json::parse(res->body);
                    //
                    //    // 反序列化
                    server_resp = j_res.get<bdw_http::ScheduleTaskResponse>();

                    sch_logger->info("finish {} scheduleServiceListInfoReport: {}", server_resp.code, res->body);
                    sch_logger->flush();
                } else {
                    sch_logger->error("error scheduleServiceListInfoReport {}, {}", res->status,
                                      httplib::to_string(res.error()));
                    return false;
                }

            } else {
                sch_logger->error("error scheduleServiceListInfoReport http request, {}",
                                  httplib::to_string(res.error()));
                return false;
            }
        } catch (const std::exception &e) {
            sch_logger->error("error scheduleServiceListInfoReport exception , {}", e.what());
            return false;

        } catch (...) {
            sch_logger->error("error scheduleServiceListInfoReport unknown exception");
            return false;

        }
        return true;

        return true;
    }

    bool scheduleServiceListInfoReport() {

        if (system_info_query_.command_service_ls.empty()) {
            sch_logger->info("scheduleServiceListInfoReport: disabled");
            return false;
        }
        const auto uuid = bdw_periodic::uuid();
        if (uuid.empty()) {
            sch_logger->error("scheduleServiceListInfoReport: no request UUID");
            return false;
        }
        bdw_http::ServiceListInfoResp resp{};
        resp.uuid = uuid;
        resp.agent_guid = s_confid_.agent_guid_;

        if (!system_info_query_.task_service_list_info(resp) || resp.code != 0) {
            sch_logger->error("scheduleServiceListInfoReport: collection failed");
            return false;
        }

        try {
            nlohmann::json j = resp;

            auto request_json = j.dump();
//            std::cout<<"#### "<<request_json<<std::endl;
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Post("/ScheduleServiceList", request_json, "application/json");
            } else {
                res = ssl_client_->Post("/ScheduleServiceList", request_json, "application/json");

            }
//            auto res = client_->Post("/ScheduleServiceList", request_json, "application/json");

            if (!res || !bdw_periodic::accepted(res->status, res->body, uuid)) {
                sch_logger->error("scheduleServiceListInfoReport: missing or invalid receipt");
                return false;
            }
            sch_logger->info("finish scheduleServiceListInfoReport");
        } catch (const std::exception &e) {
            sch_logger->error("error scheduleServiceListInfoReport exception , {}", e.what());
            return false;

        } catch (...) {
            sch_logger->error("error scheduleServiceListInfoReport unknown exception");
            return false;

        }
        return true;
    }

    bool scheduleTasksListInfoReport() {

        if (system_info_query_.command_schedule_task_ls.empty()) {
            sch_logger->info("scheduleTasksListInfoReport: disabled");
            return false;
        }
        const auto uuid = bdw_periodic::uuid();
        if (uuid.empty()) {
            sch_logger->error("scheduleTasksListInfoReport: no request UUID");
            return false;
        }
        bdw_http::ScheduleTaskListInfoResp resp{};
        resp.uuid = uuid;
        resp.agent_guid = s_confid_.agent_guid_;
        if (!system_info_query_.task_schedule_list_info(resp, s_confid_.rc_d_) || resp.code != 0) {
            sch_logger->error("scheduleTasksListInfoReport: collection failed");
            return false;
        }

        try {
            nlohmann::json j = resp;

            auto request_json = j.dump();
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Post("/ScheduleTaskList", request_json, "application/json");
            } else {
                res = ssl_client_->Post("/ScheduleTaskList", request_json, "application/json");

            }
//            auto res = client_->Post("/ScheduleTaskList", request_json, "application/json");

            if (!res || !bdw_periodic::accepted(res->status, res->body, uuid)) {
                sch_logger->error("scheduleTasksListInfoReport: missing or invalid receipt");
                return false;
            }
            sch_logger->info("finish scheduleTasksListInfoReport");
        } catch (const std::exception &e) {
            sch_logger->error("error scheduleTasksListInfoReport exception , {}", e.what());
            return false;

        } catch (...) {
            sch_logger->error("error scheduleTasksListInfoReport unknown exception");
            return false;

        }
        return true;
    }

    bool scheduleNetworkListInfoReport() {

        if (system_info_query_.command_net_ls.empty()) {
            sch_logger->info("scheduleNetworkListInfoReport: disabled");
            return false;
        }
        const auto uuid = bdw_periodic::uuid();
        if (uuid.empty()) {
            sch_logger->error("scheduleNetworkListInfoReport: no request UUID");
            return false;
        }
        bdw_http::NetworkListInfoResp resp{};
        resp.uuid = uuid;
        resp.agent_guid = s_confid_.agent_guid_;
        if (!system_info_query_.task_network_list_info(resp) || resp.code != 0) {
            sch_logger->error("scheduleNetworkListInfoReport: collection failed");
            return false;
        }

        try {
            nlohmann::json j = resp;

            auto request_json = j.dump();
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Post("/ScheduleNetworkList", request_json, "application/json");
            } else {
                res = ssl_client_->Post("/ScheduleNetworkList", request_json, "application/json");

            }
//            auto res = client_->Post("/ScheduleNetworkList", request_json, "application/json");

            if (!res || !bdw_periodic::accepted(res->status, res->body, uuid)) {
                sch_logger->error("scheduleNetworkListInfoReport: missing or invalid receipt");
                return false;
            }
            sch_logger->info("finish scheduleNetworkListInfoReport");
        } catch (const std::exception &e) {
            sch_logger->error("error scheduleNetworkListInfoReport exception , {}", e.what());
            return false;

        } catch (...) {
            sch_logger->error("error scheduleNetworkListInfoReport unknown exception");
            return false;

        }
        return true;
    }

    bool scheduleTrafficListInfoReport() {

        std::string uuid;
        gen_uuid(uuid);
        bdw_http::NetworkTrafficInfoResp resp;
        resp.uuid = uuid;
        resp.agent_guid = s_confid_.agent_guid_;
        resp.ts = 0;
        bdw_http::ScheduleTaskResponse server_resp;
        for (auto u: s_confid_.if_name_) {
            int64_t rx, tx;
            if (!system_info_query_.task_ip_config_traffic(u, rx, tx)) {
                sch_logger->error("Unable to read traffic for adapter {}", u);
                continue;
            }
            bdw_http::AdapterInfo info;
            info.name = u;
            info.rx = rx;
            info.tx = tx;
            resp.info.emplace_back(info);
        }
        if (!s_confid_.if_name_.empty() && resp.info.empty()) {
            return false;
        }
        try {
            nlohmann::json j = resp;

            auto request_json = j.dump();
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Post("/ScheduleNetworkTraffic", request_json, "application/json");
            } else {
                res = ssl_client_->Post("/ScheduleNetworkTraffic", request_json, "application/json");

            }
//            auto res = client_->Post("/ScheduleNetworkTraffic", request_json, "application/json");

            if (res) {
                if (res->status == 200) {
                    nlohmann::json j_res = nlohmann::json::parse(res->body);
                    //
                    //    // 反序列化
                    if (!j_res.at("code").is_number_integer() || j_res.at("code") != 0) return false;
                    server_resp = j_res.get<bdw_http::ScheduleTaskResponse>();

                    sch_logger->info("finish {} scheduleTrafficListInfoReport: {}", server_resp.code, res->body);
                } else {
                    sch_logger->error("error scheduleTrafficListInfoReport {}, {}", res->status,
                                      httplib::to_string(res.error()));
                    return false;
                }

            } else {
                sch_logger->error("error scheduleTrafficListInfoReport http request, {}",
                                  httplib::to_string(res.error()));
                return false;
            }
        } catch (const std::exception &e) {
            sch_logger->error("error scheduleTrafficListInfoReport exception , {}", e.what());
            return false;

        } catch (...) {
            sch_logger->error("error scheduleTrafficListInfoReport unknown exception");
            return false;

        }
        return true;
    }

    bool clientDownloadResponse(std::string &remote_url, std::string &bin_name) {


        try {
            std::ofstream file(bin_name, std::ios::out | std::ios::binary | std::ios::trunc);
            if (!file) {
                sch_logger->error("Failed to open file: {}, errno: {}", bin_name, errno);
                return false;
            }
            httplib::Result download_res;
            if (!is_ssl_) {
                download_res = client_->Get(
                        "/AgentDownload", {{"remoteUrl", remote_url}},
                        [&](const char *data, size_t data_length) {
                            file.write(data, data_length);
                            return true; // 返回true继续接收后续内容
                        });
            } else {
                download_res = ssl_client_->Get(
                        "/AgentDownload", {{"remoteUrl", remote_url}},
                        [&](const char *data, size_t data_length) {
                            file.write(data, data_length);
                            return true; // 返回true继续接收后续内容
                        });

            }
            // 发送GET请求并处理分块响应
//            auto download_res = client_->Get(
//                    "/AgentDownload", {{"remoteUrl", remote_url}},
//                    [&](const char *data, size_t data_length) {
//                        file.write(data, data_length);
//                        return true; // 返回true继续接收后续内容
//                    });

            // 检查请求结果
            if (!download_res) {
                sch_logger->error("error with http download file {} ", remote_url);
                file.close();


                return false;
            }

            // 检查HTTP状态码
            if (download_res->status != 200) {
                sch_logger->error("error with http download file {}, code:{} ", remote_url, download_res->status);
                file.close();
                return false;
            }

            // 确保所有数据写入磁盘
            file.close();

            // 验证文件完整性（可选）
            auto content_length_str = download_res->get_header_value("Content-Length");
            if (content_length_str.empty()) {
                sch_logger->warn(" http download resp without Content-Length");
            } else {
                size_t content_length = std::stoull(content_length_str); // 将字符串转换为无符号长整型
                std::ifstream file_check(bin_name, std::ios::binary | std::ios::ate);
                size_t file_size = file_check.tellg(); // 获取文件大小
                file_check.close();

                if (file_size != content_length) {
                    sch_logger->error("clientDownloadResponse error. file {}=>{}. size content_length: {} != {}",
                                      remote_url, bin_name, content_length, file_size);

                    return false;
                } else {
                    sch_logger->info("clientDownloadResponse success. file {}=>{}. size content_length: {} != {}",
                                     remote_url, bin_name, content_length, file_size);
                    return true;
                }
            }


        } catch (std::exception &ex) {
            sch_logger->error("clientDownloadResponse {} {}, {}", bin_name, remote_url, ex.what());


        } catch (...) {
            sch_logger->error("clientDownloadResponse error unk: {}", __LINE__);


        }


        return true;
    }

    bool doClientUpdate(const bdw_http::InvCommand &command) {
        try {


            std::string agent_info = command.para;
            sch_logger->warn("client update req: {} ", agent_info);
            json data = json::parse(agent_info);
            if (data.contains("name") && data.contains("version") && data.contains("path")) {
                std::string bin_name = data["name"];
                std::string version = data["version"];
                std::string path = data["path"];

                // make bak first
                file_copy_old(bin_name);
                sch_logger->info("back client bin {}  success", bin_name);

                bdw_http::AgentDownloadRequest req;

//                std::string uuid;
//                gen_uuid(uuid);
                req.uuid = command.inv_uuid;
                req.agent_guid = s_confid_.agent_guid_;
                req.target_path = path;
                req.ts = std::to_string(common_func::now());

                auto down_res = clientDownloadResponse(path, bin_name);
                if (!down_res) {
                    sch_logger->error(
                            "client update error , quit updating. \t remote url : {} ,req.uuid:{},bin_name: {}",
                            path, req.uuid, bin_name);
                    file_copy_restore(bin_name);
                    return false;
                }


                try {


                    if (chmod(bin_name.c_str(), S_IRUSR | S_IWUSR | S_IXUSR) != 0) {
                        sch_logger->error("Failed to change file permissions: {}, errno: {}", bin_name, errno);
                    }


                } catch (std::exception &ex) {
                    sch_logger->error("file.write {} {}, {}", bin_name, path, ex.what());


                } catch (...) {
                    sch_logger->error("error unk: {}", __LINE__);


                }

                sch_logger->warn("client update ,prepare all done: {}.", bin_name);
                if (bin_name == "bdw_sch") {
                    sch_logger->warn("bdw_sch module update and exit");
                    exit(0);

                }

                if (bin_name == "bdw_shell") {
                    return true;
                }
                //get old exe info
                //kill old
                if (bin_name == "bdw_daemon" or bin_name == "bdw_client") {
                    kill_bdw(9, "/var/run/" + bin_name + ".pid");

                    std::filesystem::path pid_file("/var/run/" + bin_name + ".pid");
                    if (std::filesystem::exists(pid_file)) {
//                        std::filesystem::remove(pid_file);
                        sch_logger->warn("delete /var/run/{}.pid cause for update", bin_name);

                    }
                    sch_logger->warn("kill -9 and sleep: {} ", bin_name);

                    std::this_thread::sleep_for(std::chrono::seconds(5));

                    std::filesystem::path currentPath = std::filesystem::current_path();
                    std::string curr_dir = std::filesystem::absolute(currentPath);
                    std::string inv_start_string = "./" + bin_name + " " + curr_dir + " daemon";
                    common_func::exec_by_cpp(inv_start_string, sch_logger);
                    sch_logger->warn("agent update last step :exec {}", inv_start_string);
                }


                return true;
            }


        } catch (std::exception &ex) {
            sch_logger->error("doClientUpdate.write {} {}, {}", command.para, __LINE__, ex.what());


        } catch (...) {
            sch_logger->error("doClientUpdate error unk: {}", __LINE__);


        }

        return true;
    }

    static bool doCommonSystemCommandTask(const std::string &command_json, std::string &res_string,
                                          std::shared_ptr<spdlog::logger> &logger,
                                          std::optional<bdw_inv::Deadline> deadline = std::nullopt,
                                          const std::unordered_set<std::string> *inventory = nullptr) {
        json data = json::parse(command_json);
        if (deadline && (!data.at("command").is_array() || data.at("command").empty())) {
            throw std::invalid_argument("invalid investigation command list");
        }
        res_string.clear();
        for (auto &u: data["command"]) {
            std::string command_elem_base64 = u;
            std::string command_elem = base64_decode(command_elem_base64);
            if (deadline) {
                if (command_elem.empty()) {
                    throw std::invalid_argument("empty investigation command");
                }
                // Only the local inventory template for this category qualifies.
                // Its dedicated supervisor inherits this thread's scope across fork.
                bdw_exec::CollectionScope scope(inventory && inventory->count(command_elem)
                                                ? BDW_INVESTIGATION_SCOPE : nullptr);
                res_string += collectOrdinary(command_elem, *deadline);
            } else {
                logger->info("exec command: {}", command_elem);
                res_string += common_func::exec_by_cpp(command_elem, logger);
            }
            if (res_string.size() > 1000) {
                break;
            }

        }
        res_string = res_string.substr(0, 100000);
        logger->info(" command exec res length: {}", res_string.size());
        return true;
    }

    static bool doCheckSupService(std::string &res_string, bdw_inv::Deadline deadline) {
        res_string = collectOrdinary(CHECK_SUPP, deadline);
        return true;
    };

    static bool doCheckBracketedProcess(std::string &res_string, bdw_inv::Deadline deadline) {
        res_string = collectOrdinary(CHECK_KPROC, deadline);
        return true;
    };

    bool doCheckKernelModule(std::string &res_string, bdw_inv::Deadline deadline) const {
        res_string = bdw_inv::kernel_module::report(
            s_confid_.sys_module_, s_confid_.kernel_module_reference_sig_key_, deadline);
        return true;
    }

    static bool doCheckKernelSyms(std::string &res_string, bdw_inv::Deadline deadline) {
        std::string res1 = collectOrdinary(CHECK_KSysCall, deadline);
        std::string res2 = collectOrdinary(CHECK_KSysCall1, deadline);
        res_string = res1 + "\n--raw--\n" + res2;
        //todo
        res_string = res_string.substr(0, 80000);
        return true;
    };

    static bool doCheckBashrc(std::string &res_string, bdw_inv::Deadline deadline) {
        std::string res1 = collectOrdinary(CHECK_BASHRC, deadline);
        std::string res2 = collectOrdinary(CHECK_BASHRC1, deadline);
        std::string res3 = collectOrdinary(CHECK_BASHRC2, deadline);

        res_string = res1 + "----\n" + res2 + "----\n" + res3;
        return true;
    };

    bool doRemoteClient(bdw_http::InvCommand command) const {
        std::string sure_killall("ps -aux |grep bdw_shell |grep -v grep| awk '{print $2}' |xargs kill -9");
        common_func::exec_by_cpp(sure_killall, sch_logger);
        std::ofstream fout("shell.txt");
        std::string client_shell;
        sch_logger->warn("get shell request: {}:{}", this->s_confid_.investigation_shell_addr_, command.para);

        std::string shell_addr = aes_crypt_shell_addr(this->s_confid_.investigation_shell_addr_ + ":" + command.para);
        fout << shell_addr;
        fout.flush();
        fout.close();
        std::string command_string = "./bdw_shell " + shell_addr;
        common_func::exec_by_cpp(command_string, sch_logger);
//        kill_bdw(10, "/var/run/bdw_shell.pid");

        return true;
    };

    bdw_http::ClientInvCommandResp fetchInvBatch() {
        bdw_http::ClientInvFetchCommandReq req;
        req.agent_guid = s_confid_.agent_guid_;
        gen_uuid(req.uuid);
        req.ts = common_func::now();

        const httplib::Headers headers{
            {"Content-Type", "application/json"},
            {"uuid", req.uuid},
            {"agent_guid", req.agent_guid},
            {"ts", std::to_string(req.ts)}
        };
        auto res = sendInvRequest(ch::steady_clock::now() + readTimeout, [&](auto &client) {
            return client.Get("/InvEnumerate", headers);
        });
        if (!res || res->status != 200) {
            throw std::runtime_error("investigation fetch failed");
        }
        auto batch = nlohmann::json::parse(res->body).get<bdw_http::ClientInvCommandResp>();
        if (!batch.category.empty() && (batch.agent_guid != req.agent_guid || batch.uuid != req.uuid)) {
            throw std::runtime_error("investigation response identity mismatch");
        }
        return batch;
    }

    void runInvItem(const std::string &agentGuid, const bdw_http::InvCommand &task, ch::seconds timeout) {
        using Category = bdw_http::InvestigationCategory;
        const auto deadline = ch::steady_clock::now() + timeout;
        std::string raw_res;
        switch (task.category) {
        case Category::NetLS:
        case Category::ScheduleTaskLS:
        case Category::ProcessLS:
        case Category::ServiceLS: {
            const auto &config = s_confid_.getCommandLineConfig();
            const auto &inventory = task.category == Category::NetLS ? config.net_ls :
                                    task.category == Category::ScheduleTaskLS ? config.schedule_task_ls :
                                    task.category == Category::ProcessLS ? config.process_ls : config.service_ls;
            doCommonSystemCommandTask(task.command, raw_res, sch_logger, deadline, &inventory);
            break;
        }
        case Category::ProcessDetail:
        case Category::ServiceDetail:
            doCommonSystemCommandTask(task.command, raw_res, sch_logger, deadline);
            break;
        case Category::CheckSupProcess:
            doCheckSupService(raw_res, deadline);
            break;
        case Category::CheckBracketedProcess:
            doCheckBracketedProcess(raw_res, deadline);
            break;
        case Category::CheckKernelModule:
            doCheckKernelModule(raw_res, deadline);
            break;
        case Category::CheckKernelSyms:
            doCheckKernelSyms(raw_res, deadline);
            break;
        case Category::CheckBashrc:
            doCheckBashrc(raw_res, deadline);
            break;
        case Category::RemoteClient:
            sch_logger->info(" ----case bdw_report::InvestigationCategory::RemoteClient:");

            doRemoteClient(task);
            return;
        case Category::Udf: {
            sch_logger->info("     ----case bdw_report::InvestigationCategory::ServiceLS:");

            bdw_http::ClientInvResultResp resp;
            doCommonSystemCommandTask(task.command, raw_res, sch_logger);
            resp.agent_guid = agentGuid;
            resp.inv_uuid = task.inv_uuid;
            resp.category = Category::Udf;
            resp.result_raw = raw_res;
            this->clientInvResReport(resp);
            return;
        }
        case Category::AgentUpdate:
            sch_logger->info(" ----case bdw_report::InvestigationCategory::ClientUpdate: {}",
                             task.para);

            doClientUpdate(task);
            return;
        default:
            return;
        }

        bdw_http::ClientInvResultResp resp{agentGuid, task.inv_uuid, task.category, std::move(raw_res), {}};
        if (!clientInvResReport(resp, deadline)) {
            throw std::runtime_error("investigation report failed");
        }
    }

    bool doInv(bdw_http::ClientInvCommandResp &req) {
        const auto timeout = ch::seconds(s_confid_.getStaticConfig().inv_timeout_sec);
        bool success = true;
        for (const auto &task : req.category) {
            try {
                runInvItem(req.agent_guid, task, timeout);
            } catch (...) {
                sch_logger->error("investigation item failed");
                success = false;
            }
        }
        return success;
    }

    bool clientInvResReport(bdw_http::ClientInvResultResp &req,
                            std::optional<bdw_inv::Deadline> deadline = std::nullopt) {
        try {
            const auto body = nlohmann::json(req).dump();
            auto post = [&](auto &client) {
                return client.Post("/InvResReport", body, "application/json");
            };
            auto boundedPost = [&](auto &client) {
                UploadDeadline<std::decay_t<decltype(client)>> guard(client, *deadline);
                if (ch::steady_clock::now() >= *deadline) throw bdw_inv::CollectionTimeout();
                return post(client);
            };
            auto res = deadline ? sendInvRequest(*deadline, boundedPost)
                                : (is_ssl_ ? post(*ssl_client_) : post(*client_));
            if (!res || res->status != 200) {
                return false;
            }
            if (!deadline) return nlohmann::json::accept(res->body);
            const auto ack = nlohmann::json::parse(res->body).get<bdw_http::ServerResponse>();
            return ack.code == 0 && ack.agent_guid == req.agent_guid && ack.inv_uuid == req.inv_uuid;
        } catch (...) {
            return false;
        }
    }

    bool scheduleFetchInvTask() {
        try {
            auto tasks = fetchInvBatch();
            return doInv(tasks);
        } catch (...) {
            sch_logger->error("investigation fetch failed");
            return false;
        }
    }

//    bool compareClientConfig(json& client_json) {
////        this->client_grpc_config_;
//        //first compare if name
//        auto if_name = client_json["if_name"].get<std::string>();
//        auto find_res = std::find(this->client_grpc_config_.if_name.begin(),this->client_grpc_config_.if_name.end(), if_name );
//        if(find_res == this->client_grpc_config_.if_name.end()) return false;
//        // netstat_bash_on
//        auto netstat_bash_on = client_json["netstat_bash_on"].get<std::string>();
//        if(netstat_bash_on == "on" and !this->client_grpc_config_.netstat_bash_on) return false;
//        if(netstat_bash_on == "off" and this->client_grpc_config_.netstat_bash_on) return false;
//        //compare  file_watch_list
//        std::vector<std::string >file_watch_list = client_json["file_check_list"];
//        std::unordered_set<std::string> file_watch_set(file_watch_list.begin(), file_watch_list.end());
//        if(file_watch_set != this->file_watch_path_){
//
//            return false;
//        }
//        //        if(this->client_grpc_config_.)
//        //compare sys_module
//        //compare rc_d
//        //compare file_check_list
//        //compare file_check_freq
//        //compare file_check_extension
//        //compare rule_update
//        //compare schedule_investigation
//        return true;
//    }
//
//    bool compareAndFlushClientOrRulesConfig() {
//
//        return true;
//    }

    bool scheduleRuleUpdateV2() {
//        static int count = 0;
        bdw_http::AgentRulesQueryRequest req;
        bdw_http::AgentRulesQueryResponse rep;
        std::string uuid;
        gen_uuid(uuid);
        req.query_guid = uuid;
        req.agent_guid = s_confid_.agent_guid_;
        req.agent_version = s_confid_.getClientVersion();

        req.device_category = s_confid_.device_category_;

        try {
            sch_logger->info("clientInvResReport : {}", nlohmann::json(req).dump(4));

            httplib::Headers headers;

            headers.emplace("Content-Type", "application/json");
            headers.emplace("query_guid", req.query_guid);
            headers.emplace("agent_guid", req.agent_guid);
            headers.emplace("device_category", req.device_category);
            httplib::Result res;
            if (!is_ssl_) {
                res = client_->Get("/AgentRulesDownload", headers);
            } else {
                res = ssl_client_->Get("/AgentRulesDownload", headers);

            }

//            auto res = client_->Get("/AgentRulesDownload", headers);
//            rule_update_count_++;
//            int value = rule_update_count_.load();
            int value = std::atomic_fetch_add_explicit(&rule_update_count_, 1, std::memory_order_relaxed);
//            value
//            rule_update_count_.fetch_add()
            //
            //    // 反序列化
//            response = j_res.get<ServerResponse>();
            if (res) {
                if (res->status == 200) {

//                    logger->info("res  {} scheduleRuleUpdateV2", req.query_guid);

//                    nlohmann::json j_res = nlohmann::json::parse(res->body);
                    //
                    //    // 反序列化\{

//                    s_confid_.updateConfig()
//                    rep = j_res.get<bdw_http::AgentRulesQueryResponse>();
                    sch_logger->info("finish {}'s scheduleRuleUpdateV2: {}", value, req.query_guid);
                    const auto rule_update_res = bdw_rules::apply_download(
                            s_confid_, req.query_guid, res->body);
                    sch_logger->info("\t rule update detail : {}", rule_update_res.toDetailedString());
                    // Local collectors consume capture settings from the next complete snapshot.
                    if (rule_update_res.server_addr_changed || ((value + 1) % 143 == 0)) {
                        if(isFileModifiedWithin5Minutes2("./logs/daemon.log")&&std::filesystem::directory_entry("bdw_daemon").is_regular_file()&&std::filesystem::directory_entry("bdw_client").is_regular_file() && std::filesystem::directory_entry("bdw_sch").is_regular_file()){
                            sch_logger->info(" bdw_client exit for regular restart ");

                            kill_bdw(9, "/var/run/bdw_client.pid");
//                            std::filesystem::path pid_file("/var/run/bdw_client.pid");
//                            if (std::filesystem::exists(pid_file)) {
//////                            std::filesystem::remove(pid_file);
////                                sch_logger->warn("deleting /var/run/bdw_client.pid for regular restart");
////
////                            }

                        } else{
                            sch_logger->error(" start folder error isFileModifiedWithin5Minutes2: {}  ",isFileModifiedWithin5Minutes2("./logs/daemon.log"),
                                              std::filesystem::directory_entry("bdw_daemon").is_regular_file(),
                                              std::filesystem::directory_entry("bdw_client").is_regular_file(),
                                              std::filesystem::directory_entry("bdw_sch").is_regular_file());
                        }


                    }


                } else {
                    sch_logger->error("error scheduleRuleUpdateV2 {}, {}", res->status,
                                      httplib::to_string(res.error()));
                    return false;
                }

            } else {
                sch_logger->error("error scheduleRuleUpdateV2 http request: {}", httplib::to_string(res.error()));
                return false;
            }
        } catch (const std::exception &e) {
            sch_logger->error("cannot apply rule response");
            return false;

        } catch (...) {
            sch_logger->error("error scheduleRuleUpdateV2 unknown exception");
            return false;

        }
        return true;

    }

    bool replayAlertSVC() {
//        ClientContext context;
//        bdw::AgentOnBoardResponse resp;
//        Status status = stub_->AgentOnBoardSVC(&context, info, &resp);
//
//        // Act upon its status.
//        if (!status.ok()) {
//            std::cout << status.error_code() << ": " << status.error_message()
//                      << " rpc for managementAgentOnBoardOrOnline failed" << std::endl;
//            return false;
//        } else {
//            std::cout << resp.agent_guid() << resp.code() << std::endl;
//            return true;
//        }
        sch_logger->info("do nothing replayAlertSVC");
        return true;
    }
};

#endif //BDW_CLE_SCHEDULE_TASK_HTTP_H
