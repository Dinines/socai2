#pragma once

#include "poll_update.h"

namespace bdw_update {
// The caller persists the seven business fields before sending. A retry may
// refresh only the transport envelope and never repeats a local switch.
inline int reportUpdate(httplib::Client& client, const Key& key, const std::string& taskId,
                        const Json& report) {
    using detail::require;
    detail::checkUuid(taskId);
    require(report.is_object() && report.size() == 7);
    detail::checkId(report.at("agent_guid").get<std::string>(), 100);
    detail::checkId(report.at("package_id").get<std::string>(), 64);
    detail::checkId(report.at("stage").get<std::string>(), 64);
    const auto& seq = report.at("seq");
    require(seq.is_number_integer() && seq > 0 && seq <= 4);
    require(report.at("components").is_array() && report.at("error_code").is_string() &&
            report.at("running_version").is_string());

    unsigned char nonce[16];
    require(RAND_bytes(nonce, sizeof(nonce)) == 1);
    Json payload = report;
    payload["nonce"] = detail::encodeHex(nonce, sizeof(nonce));
    const auto now = std::chrono::system_clock::now().time_since_epoch();
    payload["sent_at"] = std::chrono::duration_cast<std::chrono::seconds>(now).count();

    httplib::Request request;
    request.method = "POST";
    request.path = "/AgentUpdate/" + taskId + "/report";
    request.body = payload.dump();
    require(request.body.size() <= 4096);
    const auto mac = detail::mac(key, "POST\n" + request.path + "\n" + request.body);
    request.set_header("Content-Type", "application/json");
    request.set_header("X-BDW-MAC", mac);
    std::string body;
    request.content_receiver = [&](const char* data, size_t size, uint64_t, uint64_t) {
        if (size > 8192 - body.size()) return false;
        body.append(data, size);
        return true;
    };
    client.set_follow_location(false);
    client.set_decompress(false);
    const auto reply = client.send(request);
    require(reply && (reply->status == 200 || reply->status == 409));
    require(reply->get_header_value_count("X-BDW-MAC") == 1);
    const auto received = reply->get_header_value("X-BDW-MAC");
    const auto expected = detail::mac(key, "REPLY\n" + mac + "\n" +
                                          std::to_string(reply->status) + "\n" + body);
    require(received.size() == expected.size() &&
            CRYPTO_memcmp(received.data(), expected.data(), expected.size()) == 0);
    if (reply->status == 409) {
        require(body == "{}");
        return 409;
    }
    std::set<std::string> fields;
    const auto ack = Json::parse(body, [&](int depth, Json::parse_event_t event, Json& value) {
        require(depth <= 1);
        if (event == Json::parse_event_t::key)
            require(fields.insert(value.get<std::string>()).second);
        return true;
    });
    require(ack.is_object() && ack.size() == 3 && ack.at("task_id") == taskId &&
            ack.at("accepted_seq").is_number_integer() && ack.at("accepted_seq") == seq &&
            ack.at("state") == report.at("stage"));
    return 200;
}
} // namespace bdw_update
