#pragma once
#include "confid.h"
#include "re2match.h"

namespace bdw_rules {
inline confid_::ConfigManager::ConfigUpdateResult apply_download(
        confid_::ConfigManager &config, const std::string &request_id, const std::string &body) {
    // ScalaPB renders repeated fields as arrays, including intentionally empty lists.
    // An error can also be HTTP 200, with no matching request id and no network object.
    const auto response = nlohmann::json::parse(body, nullptr, false);
    if (response.is_discarded() || body.find('\0') != std::string::npos ||
        !re2match::validate_download(response, request_id)) {
        throw confid_::ConfigException("Invalid rule response");
    }
    // The hand-written HTTP DTO omits file_ioc.id. Keep all fields here.
    return config.updateConfig(body);
}
}
