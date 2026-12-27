//
// Created by lychee on 25-3-12.
//
#pragma once
#ifndef BDW_HTTP_ALERT_REPORT_H
#define BDW_HTTP_ALERT_REPORT_H
#ifndef CPPHTTPLIB_HTTPLIB_H
#define CPPHTTPLIB_OPENSSL_SUPPORT

#include "httplib.h"

#endif
#ifndef BDW_CLE_HTTP_STRU_H

#include "http_stru.h"

#endif
#ifndef  BDW_HTTP_THREAD_QUEUE_H

#include "thread_queue.h"

#endif

class AlertReportHttp {
private:
    std::unique_ptr<httplib::Client> client_;
    std::unique_ptr<httplib::SSLClient> ssl_client_;

    //    std::unique_ptr<httplib::Client> client_;
    std::string agent_guid_;
    std::string license_guid_;
    std::string agent_version_;
    std::string device_category_;
    std::string http_server_addr_;
    std::string https_server_addr_;

    std::atomic_int64_t alert_count_{0};
    std::unordered_set<std::string> if_names_;
    bool is_ssl_{false};
    std::string ssl_key_path_;

public:
    AlertReportHttp( const std::string http_server_addr,
                     const std::string https_server_addr,
                     const std::string agent_guid,
                     const std::string agent_version,
                     const std::string license_guid,
                     const std::string device_category,
                     const std::unordered_set<std::string> if_names,
                     const bool is_ssl,  const std::string ssl_key_path
    );

    bool reportAlertSVC(bdw_http::AlertReport *report);

    bool agentInfoReport();

    void processAlertFromQueue(threadsafe_queue<bdw_http::AlertReport> &alert_queue);

    bool gen_uuid(std::string &uuid);

    void greet();
};

#endif //BDW_HTTP_ALERT_REPORT_H
