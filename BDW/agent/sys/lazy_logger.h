#pragma once

#include <memory>
#include "spdlog/spdlog.h"

namespace bdw_log {
using LoggerPtr = std::shared_ptr<spdlog::logger>;

// The handle is inert. Each accessor owns one C++17 thread-safe local static.
class LazyLogger {
public:
    constexpr explicit LazyLogger(LoggerPtr& (*accessor)()) : accessor_(accessor) {}
    LoggerPtr& get() const { return accessor_(); }
    operator LoggerPtr&() const { return get(); }
    spdlog::logger* operator->() const { return get().get(); }
    spdlog::logger& operator*() const { return *get(); }

private:
    LoggerPtr& (*accessor_)();
};
}
