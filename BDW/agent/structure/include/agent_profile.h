#pragma once

#include <string>
#include <unordered_set>
#include <utility>
#include <sys/utsname.h>

#include "adapter_summary.h"
#include "host_info.h"
#include "http_stru.h"

namespace bdw_host {
    // Kernel strings may contain arbitrary bytes. Replace invalid UTF-8 only in host metadata.
    inline std::string profileText(const std::string &text) {
        const auto encoded = nlohmann::json(text).dump(
                -1, ' ', false, nlohmann::json::error_handler_t::replace);
        return nlohmann::json::parse(encoded).get<std::string>();
    }

    inline bdw_http::AgentOnBoardRequest agentProfile(
            const std::string &guid, const std::string &version,
            const std::string &category, const std::string &license,
            const std::unordered_set<std::string> &configured) {
        struct utsname system{};
        std::string kernel;
        if (::uname(&system) == 0) {
            kernel = std::string(system.sysname) + " " + system.release + " " + system.machine;
        }

        auto name = hostname();
        while (!name.empty() && (name.back() == '\n' || name.back() == '\r')) {
            name.pop_back();
        }

        auto adapters = summarizeAdapters(configured);
        return {guid, profileText(kernel), version, category, std::move(adapters.text),
                profileText(name), std::move(adapters.pairs), license};
    }
}
