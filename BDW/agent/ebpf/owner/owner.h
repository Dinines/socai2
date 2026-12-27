#pragma once
#include <cstdint>
#include <string>

namespace bdw::owner {
// A found result identifies a current socket holder, not its original creator.
// Only unavailable permits the caller to select the legacy backend.
enum class Status { found, unknown, unavailable };
Status lookup(const std::string& src_ip, uint32_t src_port, const std::string& dst_ip,
              uint32_t dst_port, uint16_t protocol, uint64_t& pid, char (&text)[256]);
Status lookup_syn(const std::string& src_ip, uint32_t src_port, const std::string& dst_ip,
                  uint32_t dst_port, uint32_t sequence, uint64_t& pid, char (&text)[256]);
void stop();
} // namespace bdw::owner
