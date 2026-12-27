#pragma once

#include <array>
#include <chrono>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>

#include <openssl/crypto.h>
#include <openssl/hmac.h>
#include <openssl/rand.h>
#include <httplib.h>
#include <nlohmann/json.hpp>
#include "config/client_version.h"

namespace bdw_update {
using Json = nlohmann::json;
using Key = std::array<unsigned char, 32>;
// Protocol 2 supports a signed worker-only bundle as well as legacy releases.
inline constexpr std::array<const char*,2> managedNames{"bdw_client","bdw_sch"};
inline constexpr std::array<const char*,3> releaseNames{managedNames[0],managedNames[1],"bdw_shell"};

// A missing legacy member never implies that a bundle is worker-only.
// The original installation remains a complete, separately verified package.
inline bool verifyReleaseSet(const Json& manifest, bool base=false) {
    if (!manifest.is_object() || !manifest.contains("components")) return false;
    const auto& members = manifest.at("components");
    if (!members.is_object()) return false;
    for (auto name : managedNames)
        if (!members.contains(name) || !members.at(name).is_string()) return false;
    if (manifest.contains("bundle_format"))
        return !base && manifest.at("bundle_format") == "workers-v2" &&
               members.size() == managedNames.size();
    return members.size() == releaseNames.size() && members.contains("bdw_shell") &&
           members.at("bdw_shell").is_string();
}

struct ClaimResult {
    int status;
    std::optional<Json> task;
};

namespace detail {
inline void require(bool condition) {
    if (!condition) throw std::runtime_error("invalid claim exchange");
}

inline void checkId(const std::string& value, size_t limit) {
    require(!value.empty() && value.size() <= limit &&
            value.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
                == std::string::npos);
}

inline void checkInstances(const Json& instances) {
    require(instances.is_object() && instances.size() == managedNames.size());
    std::set<std::string> seen;
    for (auto name : managedNames) {
        const auto id = instances.at(name).get<std::string>();
        checkId(id, 100);
        require(seen.insert(id).second);
    }
}

inline void checkUuid(const std::string& id) {
    require(id.size() == 36);
    for (size_t i = 0; i < id.size(); ++i) {
        if (i == 8 || i == 13 || i == 18 || i == 23) require(id[i] == '-');
        else require((id[i] >= '0' && id[i] <= '9') || (id[i] >= 'a' && id[i] <= 'f'));
    }
}

inline std::string encodeHex(const unsigned char* bytes, size_t length) {
    constexpr char digits[] = "0123456789abcdef";
    std::string result;
    result.reserve(2 * length);
    for (size_t i = 0; i < length; ++i) {
        result.push_back(digits[bytes[i] >> 4]);
        result.push_back(digits[bytes[i] & 15]);
    }
    return result;
}

inline std::string mac(const Key& key, const std::string& message) {
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned int length = 0;
    require(HMAC(EVP_sha256(), key.data(), key.size(),
                 reinterpret_cast<const unsigned char*>(message.data()), message.size(),
                 digest, &length) != nullptr && length == 32);
    return encodeHex(digest, length);
}

inline Json parseTask(const std::string& body, const std::string& agent,
                      const std::optional<std::string>& taskId, const std::string& running = CLIENT_VERSION) {
    // A claim is a flat object. Reject duplicates before the parser can overwrite them.
    std::set<std::string> keys;
    auto task = Json::parse(body, [&](int depth, Json::parse_event_t event, Json& value) {
        require(depth <= 1);
        if (event == Json::parse_event_t::key)
            require(keys.insert(value.get<std::string>()).second);
        return true;
    });
    require(task.is_object() && task.size() == 6 && task.at("state") == "claimed" &&
            task.at("agent_guid") == agent && task.at("from_version") == running);
    checkUuid(task.at("task_id").get<std::string>());
    if (taskId) require(task.at("task_id") == *taskId);
    checkId(task.at("package_id").get<std::string>(), 64);
    const auto target = task.at("target_version").get<std::string>();
    checkId(target, 50);
    const std::string& version = running;
    const auto family = version.substr(0, version.find_first_of("0123456789"));
    require(target != version && target.rfind(family, 0) == 0 && target.size() > family.size());
    return task;
}
} // namespace detail

// One metadata request. No retries, scheduling, downloads, or activation.
inline ClaimResult pollUpdate(httplib::Client& client, const Key& key, const std::string& agent,
                              const Json& instances, const std::optional<std::string>& taskId,
                              const std::string& running = CLIENT_VERSION, int protocol = 1) {
    using detail::require;
    detail::checkId(agent, 100);
    detail::checkInstances(instances);
    if (taskId) detail::checkUuid(*taskId);
    unsigned char nonce[16];
    require(RAND_bytes(nonce, sizeof(nonce)) == 1);
    const auto now = std::chrono::system_clock::now().time_since_epoch();
    require(protocol==1 || protocol==2);
    Json payload = {{"agent_guid", agent}, {"protocol", protocol}, {"platform", "linux"},
                    {"arch", "x86_64"}, {"running_version", running},
                    {"instances", instances}, {"nonce", detail::encodeHex(nonce, sizeof(nonce))},
                    {"sent_at", std::chrono::duration_cast<std::chrono::seconds>(now).count()}};
    if (taskId) payload["task_id"] = *taskId;

    httplib::Request req;
    req.method = "POST";
    req.path = "/AgentUpdate/claim";
    req.body = payload.dump();
    require(req.body.size() <= 4096);
    const auto signature = detail::mac(key, req.method + "\n" + req.path + "\n" + req.body);
    req.set_header("Content-Type", "application/json");
    req.set_header("X-BDW-MAC", signature);

    std::string body;
    req.content_receiver = [&](const char* data, size_t size, uint64_t, uint64_t) {
        if (size > 8192 - body.size()) return false;
        body.append(data, size);
        return true;
    };
    client.set_follow_location(false);
    client.set_decompress(false);
    const auto reply = client.send(req);
    require(reply && (reply->status == 200 || reply->status == 204 || reply->status == 409));
    require(reply->get_header_value_count("X-BDW-MAC") == 1);
    const auto received = reply->get_header_value("X-BDW-MAC");
    const auto expected = detail::mac(key, "REPLY\n" + signature + "\n" +
                                            std::to_string(reply->status) + "\n" + body);
    require(received.size() == expected.size() &&
            CRYPTO_memcmp(received.data(), expected.data(), expected.size()) == 0);
    if (reply->status == 204) {
        // cpp-httplib skips the body reader for 204.
        require(body.empty() && !reply->has_header("Transfer-Encoding") &&
                (!reply->has_header("Content-Length") ||
                 (reply->get_header_value_count("Content-Length") == 1 &&
                  reply->get_header_value("Content-Length") == "0")));
        return {204, std::nullopt};
    }
    if (reply->status == 409) {
        require(body == "{}");
        return {409, std::nullopt};
    }
    return {200, detail::parseTask(body, agent, taskId, running)};
}
} // namespace bdw_update
