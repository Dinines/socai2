#pragma once
// Compatibility values for older client-config.json files without the local keys.
namespace bdw_config {
inline constexpr int inv_workers = 2;
inline constexpr int inv_timeout_sec = 120;
} // namespace bdw_config
