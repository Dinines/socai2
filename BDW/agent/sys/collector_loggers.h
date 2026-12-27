#pragma once

#include "lazy_logger.h"
#include "spdlog/sinks/rotating_file_sink.h"

inline constexpr bdw_log::LazyLogger cbpf_collect_logger{[]() -> bdw_log::LoggerPtr& {
    static auto instance = spdlog::rotating_logger_mt("cbpf_collect_logger", "logs/cbpf_collect_logger.log", 1048576 * 10, 3);
    return instance;
}};

inline constexpr bdw_log::LazyLogger alert_report_logger{[]() -> bdw_log::LoggerPtr& {
    static auto instance = spdlog::rotating_logger_mt("alert_report_logger", "logs/alert_report_logger.log", 1048576 * 20, 3);
    return instance;
}};
