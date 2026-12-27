#pragma once

#include <cstdio>
#include <cstring>
#include <fstream>
#include <memory>
#include <nlohmann/json.hpp>
#include <string>
#include <string_view>
#include <sys/wait.h>

namespace bdw_periodic {

// Same UUIDv4 layout as the installer. Unlike the local millisecond/counter
// sequence this does not restart in the same namespace on every installation.
inline std::string uuid() {
    unsigned char bytes[16];
    std::ifstream random("/dev/urandom", std::ios::binary);
    if (!random.read(reinterpret_cast<char*>(bytes), sizeof(bytes))) return {};
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    constexpr char hex[] = "0123456789abcdef";
    std::string id;
    id.reserve(36);
    for (unsigned i = 0; i < sizeof(bytes); ++i) {
        if (i == 4 || i == 6 || i == 8 || i == 10) id += '-';
        id += hex[bytes[i] >> 4];
        id += hex[bytes[i] & 15];
    }
    return id;
}

constexpr std::size_t serviceLimit = 100000;

inline bool hasText(std::string_view value) {
    // UTF-8 White_Space. Do not change the process locale or the submitted bytes.
    constexpr std::string_view spaces[] = {
        "\u0085", "\u00a0", "\u1680", "\u2000", "\u2001", "\u2002", "\u2003",
        "\u2004", "\u2005", "\u2006", "\u2007", "\u2008", "\u2009", "\u200a",
        "\u2028", "\u2029", "\u202f", "\u205f", "\u3000"
    };
    while (!value.empty()) {
        const auto start = value.find_first_not_of(" \t\r\n\v\f");
        if (start == std::string_view::npos) return false;
        value.remove_prefix(start);
        if (static_cast<unsigned char>(value.front()) < 0x80) return true;
        const auto prior = value.size();
        for (auto blank : spaces) {
            if (value.substr(0, blank.size()) == blank) {
                value.remove_prefix(blank.size());
                break;
            }
        }
        if (value.size() == prior) return true;
    }
    return false;
}

// Keep draining a failed source before pclose, but never publish a prefix.
inline bool appendResult(FILE* pipe, std::string& result, int (*finish)(FILE*),
                         std::size_t limit = std::string::npos) {
    if (!pipe) return false;
    std::unique_ptr<FILE, int (*)(FILE*)> input(pipe, finish);
    const auto before = result.size();
    bool valid = before <= limit;
    char buf[4096];
    while (const auto count = std::fread(buf, 1, sizeof(buf), input.get())) {
        if (!valid) continue;
        if (count > limit - result.size() || std::memchr(buf, 0, count)) {
            valid = false;
            continue;
        }
        result.append(buf, count);
    }
    const bool complete = std::feof(input.get()) && !std::ferror(input.get());
    const int status = finish(input.release());
    if (valid && complete && status != -1 && WIFEXITED(status) && WEXITSTATUS(status) == 0)
        return true;
    result.resize(before);
    return false;
}

inline bool accepted(int status, const std::string& body, const std::string& requestId) {
    if (status != 200 || requestId.empty()) return false;
    const auto response = nlohmann::json::parse(body, nullptr, false);
    return response.is_object() && response.contains("code") &&
           response["code"].is_number_integer() && response["code"] == 0 &&
           response.contains("uuid") && response["uuid"].is_string() &&
           response["uuid"] == requestId;
}

} // namespace bdw_periodic
