//
// Created by lychee on 25-3-19.
//

#ifndef BDW_HTTP_SCH_LOGGER_H
#define BDW_HTTP_SCH_LOGGER_H
#include "../../sys/lazy_logger.h"
#include "spdlog/sinks/daily_file_sink.h"
// #include "spdlog/sinks/.h"
#include "spdlog/sinks/rotating_file_sink.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "spdlog/spdlog.h"

inline constexpr bdw_log::LazyLogger sch_logger{[]() -> bdw_log::LoggerPtr& {
    static auto instance = spdlog::rotating_logger_mt("process_logger", "logs/schedule.log", 1048576 * 20, 3);
    return instance;
}};

#endif //BDW_HTTP_SCH_LOGGER_H
