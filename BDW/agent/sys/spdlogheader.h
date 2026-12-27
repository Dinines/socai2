//
// Created by lychee on 25-3-18.
//

#ifndef BDW_HTTP_SPDLOGHEADER_H
#define BDW_HTTP_SPDLOGHEADER_H


#include "lazy_logger.h"
#include "spdlog/sinks/daily_file_sink.h"
// #include "spdlog/sinks/.h"
#include "spdlog/sinks/rotating_file_sink.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "spdlog/spdlog.h"

inline constexpr bdw_log::LazyLogger logger_daily_console{[]() -> bdw_log::LoggerPtr& {
    static auto console = std::make_shared<spdlog::sinks::stdout_color_sink_mt>();
    static auto file = std::make_shared<spdlog::sinks::rotating_file_sink_mt>("logs/client.log", 1048576 * 20, 3);
    static auto instance = std::make_shared<spdlog::logger>(spdlog::logger("logger_daily", {console, file}));
    return instance;
}};


#endif //BDW_HTTP_SPDLOGHEADER_H
