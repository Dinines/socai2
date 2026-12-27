//
// Created by lychee on 25-3-12.
//
#include "alert_report.h"
#include "agent_profile.h"
#include "spdlog/sinks/rotating_file_sink.h"


#include "../../sys/collector_loggers.h"

AlertReportHttp::AlertReportHttp( const std::string http_server_addr,
                                  const std::string https_server_addr,
                                  const std::string agent_guid,
                                  const std::string agent_version,
                                  const std::string license_guid,
                                  const std::string device_category,
                                  const std::unordered_set<std::string> if_names,
                                  const bool is_ssl,  const std::string ssl_key_path
) :  is_ssl_(is_ssl),
    ssl_key_path_(ssl_key_path) {
    alert_report_logger->info("http_server_addr {} \r\n https_server_addr {} \r\n is_ssl {} \r\n  ssl_key_path {} \r\n",
                              http_server_addr, https_server_addr,is_ssl, ssl_key_path );
    alert_report_logger->flush();
    if (is_ssl_ && ssl_key_path_.empty()) {
        alert_report_logger->error("SSL certificate file not found: {}", ssl_key_path_);
        exit(1);
    }

    agent_guid_ = agent_guid;
    agent_version_ = agent_version;
    license_guid_ = license_guid;
    if_names_ = if_names;
    device_category_ = device_category;
    alert_count_.store(0);
//
if(is_ssl_){
    https_server_addr_ = https_server_addr;
    size_t colon_pos = https_server_addr.find(':');
    if (colon_pos == std::string::npos) {
        alert_report_logger->error("Invalid server address format: {}", https_server_addr_);
        exit(1);
    }
//    ssl_key_path_ = ssl_key_path;
    std::string host_ip = https_server_addr_.substr(0, colon_pos);
    int port = std::stoi(https_server_addr_.substr(colon_pos + 1));
    ssl_client_ = std::make_unique<httplib::SSLClient>(host_ip,port);
    ssl_client_->set_ca_cert_path(ssl_key_path_);
    if (!ssl_client_->is_valid()) {
        alert_report_logger->error("AlertReportHttp ssl_client_ is_valid failed {}", https_server_addr_);
        exit(0);
    }
    ssl_client_->set_keep_alive(true);
    ssl_client_->set_connection_timeout(5, 0);    // 连接超时 5 秒
    ssl_client_->set_read_timeout(10, 0);         // 读取超时 10 秒
    ssl_client_->set_write_timeout(5, 0);
    alert_report_logger->info("http SSL client start: {} {}",https_server_addr_, ssl_key_path_);

}else{
    http_server_addr_ = http_server_addr;

    client_ = std::make_unique<httplib::Client>(http_server_addr_);
    if (!client_->is_valid()) {
        alert_report_logger->error("AlertReportHttp is_valid failed {}", http_server_addr_);
        exit(0);
    }
    client_->set_keep_alive(true);
    client_->set_connection_timeout(5, 0);    // 连接超时 5 秒
    client_->set_read_timeout(10, 0);         // 读取超时 10 秒
    client_->set_write_timeout(5, 0);
    alert_report_logger->info("http  client start: {}", http_server_addr_);

}


//    client_->


}

bool AlertReportHttp::reportAlertSVC(bdw_http::AlertReport *report) {
//AlertReport
    alert_report_logger->warn(" do  reportAlertSVC  ");

    nlohmann::json j = *report;

    auto request_json = j.dump();
//    alert_report_logger->warn(" alert {}  ", request_json);


    //
    //
    //    // 反序列化
//        alertResponse = j_res.get<AlertResponse>();
    try {
        httplib::Result res;
        if(!is_ssl_){
            res = client_->Post("/AlertReport", request_json, "application/json");
        }else{
            res = ssl_client_->Post("/AlertReport", request_json, "application/json");

        }
//        auto
        if (res) {
            if (res->status == 200) {
                nlohmann::json j_res = nlohmann::json::parse(res->body);
                //
                //    // 反序列化
                if (!j_res.at("code").is_number_integer() || j_res.at("code") != 0) return false;
                auto resp = j_res.get<bdw_http::AlertResponse>();

                alert_report_logger->info("finish {} reportAlertSVC: {}", resp.code, res->body);
            } else {
                alert_report_logger->error("error reportAlertSVC {}, {}", res->status,
                                           httplib::to_string(res.error()));
                return false;
            }

        } else {
            alert_report_logger->error("error reportAlertSVC http request, {}", httplib::to_string(res.error()));
            return false;
        }
    } catch (const std::exception &e) {
        alert_report_logger->error("error reportAlertSVC exception , {}", e.what());
        return false;

    } catch (...) {
        alert_report_logger->error("error reportAlertSVC unknown exception");
        return false;

    }

//        if (!status.ok()) {
//            alert_report_logger->error("error report reportAlertSVC code: {}, msg: {}, r_id: {}", status.error_code(),
//                                 status.error_message(), report->uuid());
////            std::string path = "alert.db";
////            Sqlite3Wrapper sql_client(path);
////
////
////            sql_client.createTableAlert();
////            sql_client.insertAlertInfo(*report);
//            return false;
//        }
    return true;
}

bool AlertReportHttp::agentInfoReport() {
    //AgentInfoReport
    //step1 get client info
    alert_report_logger->info("processing  agentInfoReport");
    const auto request = bdw_host::agentProfile(
            agent_guid_, agent_version_, device_category_, license_guid_, if_names_);
    alert_report_logger->info("xxx0");

    bdw_http::AgentOnBoardResponse response;
    nlohmann::json request_j = request;
    auto request_json = request_j.dump();

    // Act upon its status.
    try {
        httplib::Result res;
        if(!is_ssl_){
            res = client_->Post("/AgentInfoReport", request_json, "application/json");
        }else{
            res = ssl_client_->Post("/AgentInfoReport", request_json, "application/json");

        }
//        auto res = client_->Post("/AgentInfoReport", request_json, "application/json");

        if (res) {
            if (res->status == 200) {
                nlohmann::json j_res = nlohmann::json::parse(res->body);
                //
                //    // 反序列化
                if (!j_res.at("code").is_number_integer() || j_res.at("code") != 0) return false;
                response = j_res.get<bdw_http::AgentOnBoardResponse>();
                if (response.status != bdw_http::ClientStatus::Online) return false;

                alert_report_logger->info("finish {} AgentInfoReport: {}", response.agent_guid, res->body);
            } else {
                alert_report_logger->error("error AgentInfoReport {}, {}, {}", res->status, res->body,
                                           httplib::to_string(res.error()));
                return false;
            }

        } else {
            alert_report_logger->error("error AgentInfoReport http request, {}", httplib::to_string(res.error()));
            return false;
        }
    } catch (const std::exception &e) {
        alert_report_logger->error("error AgentInfoReport exception , {}", e.what());
        return false;

    } catch (...) {
        alert_report_logger->error("error AgentInfoReport unknown exception");
        return false;

    }

    return true;


}


std::string int_to_base64(uint64_t value) {
    const std::string chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    if (value == 0) {
        return "A";
    }

    std::string result;
    while (value > 0) {
        int index = (value & 0x3F);
        result = chars[index] + result;
        value >>= 6;
    }

    return result;
}

bool AlertReportHttp::gen_uuid(std::string &uuid) {
    uint64_t current_count = std::atomic_fetch_add_explicit(&alert_count_, 1, std::memory_order_relaxed);
    if (current_count % 10000 == 0) {
        alert_count_.store(1);
    }
    auto now_t = common_func::now();

    std::string timestamp_str = std::to_string(now_t);
    std::string count_str = int_to_base64(current_count);

    uuid = timestamp_str + "_" + count_str;

    return true;
}

void AlertReportHttp::processAlertFromQueue(threadsafe_queue<bdw_http::AlertReport> &alert_queue) {
    while (auto res_alert = alert_queue.wait_and_pop()) {
        std::string uuid;
        gen_uuid(uuid);
        auto alert = res_alert.get();

        alert->uuid = uuid;
        alert->agent_guid = (agent_guid_);
        if (!this->reportAlertSVC(res_alert.get())) {
            alert_report_logger->warn("Alert report failed, category={}",
                                       static_cast<int>(alert->alert_template_category));
        }

    }

}

void AlertReportHttp::greet() {
    httplib::Headers headers;
    headers.emplace("Content-Type", "application/json");
    headers.emplace("key1", "test01");
    auto res = client_->Get("/greet", headers);
    std::cout << res->body << res->status << std::endl;
}
