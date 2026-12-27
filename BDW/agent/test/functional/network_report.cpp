#include "http_stru.h"

int main() {
    // The periodic collector supplies raw_info and leaves the nested info at its defaults.
    bdw_http::NetworkListInfoResp report;
    report.code = 0;
    report.raw_info = "first\nsecond\n";
    const auto matches = [&](int local, int remote) {
        const nlohmann::json body = report;
        const auto &info = body.at("info");
        return info.at("local_port").is_number_integer() && info.at("local_port") == local &&
               info.at("remote_port").is_number_integer() && info.at("remote_port") == remote &&
               body.at("raw_info") == *report.raw_info && body.at("net_list_info").empty();
    };
    if (!matches(0, 0)) {
        return 1;
    }
    report.info.remote_port = 443;
    if (!matches(0, 443)) {
        return 2;
    }
    report.info.local_port = 49152;
    return matches(49152, 443) ? 0 : 3;
}
