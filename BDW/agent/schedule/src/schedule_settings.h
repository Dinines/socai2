#pragma once

#include <atomic>
#include <memory>
#include <string>
#include <unordered_set>
#include <utility>

struct ScheduleSettings {
    std::unordered_set<std::string> file_check_list;
    std::unordered_set<std::string> if_name;
    std::string rc_d;
    std::string sys_module;
};

// Only the main scheduler publishes. Each task holds a single immutable snapshot.
class PublishedSettings {
public:
    explicit PublishedSettings(ScheduleSettings initial)
        : current_(std::make_shared<const ScheduleSettings>(std::move(initial))) {}

    void publish(ScheduleSettings settings) {
        std::atomic_store(&current_, std::make_shared<const ScheduleSettings>(std::move(settings)));
    }

    std::shared_ptr<const ScheduleSettings> snapshot() const {
        return std::atomic_load(&current_);
    }
private:
    std::shared_ptr<const ScheduleSettings> current_;
};
