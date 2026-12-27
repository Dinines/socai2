//
// Created by lychee on 25-3-14.
//

#ifndef BDW_HTTP_NET_DETECT_H
#define BDW_HTTP_NET_DETECT_H

#include "../sys/lazy_logger.h"
#include <array>
#include <cstring>
#include <mutex>
#include <thread>
#include <condition_variable>
#include <deque>
#include <optional>
#include "../ebpf/owner/owner.h"
#include "../ebpf/exec/collect_scope.hpp"
#include "network_owner.h"

#include <fstream>
#include <unordered_map>
#include "thread_queue.h"
#include "alert_enqueue.h"
#include "re2match.h"
#include "http_stru.h"
#include "decision.h"
#include "spdlog/sinks/rotating_file_sink.h"
#include "spdlog/sinks/stdout_color_sinks.h"
#include "spdlog/spdlog.h"


namespace net_hs_scanner {
    inline constexpr bdw_log::LazyLogger net_scan_logger{[]() -> bdw_log::LoggerPtr& {
        static auto instance = spdlog::rotating_logger_mt("net_scan_logger", "logs/net_scan_logger.log", 1048576 * 20, 3);
        return instance;
    }};

    inline std::string netstat_pid(const char *dst_addr, int src_port, int dst_port, int protocol) {
        // boost::format fc;

        // std::string command = (fc % dst_addr % dst_port % src_port).str();

        char command[256];
        memset(command, 0, sizeof(command));
        if (protocol == 6) {
            // fc = boost::format(" netstat -antlp |grep %s:%d|grep :%s");
            snprintf(command,
                     sizeof(command),
                     "netstat -antlp |grep %s:%d|grep :%d",
                     dst_addr,
                     dst_port,
                     src_port);
        } else {
            snprintf(command,
                     sizeof(command),
                     "netstat -anulp |grep %s:%d|grep :%d",
                     dst_addr,
                     dst_port,
                     src_port);
        }
        std::string result;
        try {
            std::array<char, 128> buffer;
            bdw_exec::CollectionScope scope(BDW_NETWORK_SCOPE);
            FILE *pipe = popen(command, "r");
            if (!pipe) return "";
            while (fgets(buffer.data(), 128, pipe) != nullptr) {
                result += buffer.data();
            }
            if (pclose(pipe) != 0) return {};
        }
        catch (const std::runtime_error &e) {
            net_scan_logger->error("netstat_pid error :{} {}", command, e.what());
        }
        catch (const std::exception &e) {
            net_scan_logger->error("netstat_pid error :{} {}", command, e.what());
        }
        catch (...) {
            net_scan_logger->error("netstat_pid unk error :{} {}", command, __LINE__);
        }

        return result;
    }

    int get_socket_process_name_from_ns(
            const char *dst_addr, int src_port, int dst_port, int protocol, char (&process_name)[256],
            std::string_view source = {}) {
        const auto rows = netstat_pid(dst_addr, src_port, dst_port, protocol);
        const int pid = owner_pid(rows, dst_addr, src_port, dst_port, protocol, source);
        if (pid < 0) return -1;
        std::ifstream fin("/proc/" + std::to_string(pid) + "/cmdline", std::ios::binary);
        char raw[sizeof(process_name)];
        fin.read(raw, sizeof(raw));
        if (fin.bad() || !owner_text(std::string_view(raw, fin.gcount()), process_name)) return -1;
        return pid;
    }

    struct pair_hash {
        template <class T1, class T2>
        std::size_t operator()(const std::pair<T1, T2>& p) const {
            auto hash1 = std::hash<T1>{}(p.first);
            auto hash2 = std::hash<T2>{}(p.second);
            return hash1 ^ hash2; // 简单的哈希组合
        }
    };
    using SummaryMap = std::unordered_map<std::pair<std::string, uint32_t>, uint64_t,pair_hash>;

    bool update_summary(const bdw_http::SocketTuple& data, SummaryMap& summary) {
        // 检查 summary 的大小是否超过阈值


        // 使用目的 IP 和端口作为键
        std::pair<std::string, uint32_t> key(data.dst_ip, data.dst_port);

        // 更新统计信息
        summary[key]++;

        return true;
    }

    using Interfaces = std::unordered_map<unsigned, std::string>;

    inline int legacy_lookup(const bdw_http::SocketTuple &sc, char (&text)[256]) {
        return get_socket_process_name_from_ns(sc.dst_ip.c_str(), sc.src_port, sc.dst_port,
                                               sc.protocol, text, sc.src_ip);
    }

    class PacketFilter {
    public:
        // Direct callers can still use the compatibility provider without libbpf.
        using Legacy = decltype(&legacy_lookup);
        using Index = unsigned (*)(const char *);
        explicit PacketFilter(Legacy legacy = legacy_lookup) : legacy_(legacy) {}
        PacketFilter(decltype(&bdw::owner::lookup) lookup, decltype(&bdw::owner::stop) stop,
                     Index index, Legacy legacy = legacy_lookup,
                     decltype(&bdw::owner::lookup_syn) syn = nullptr)
            : legacy_(legacy), lookup_(lookup), stop_(stop), index_(index), syn_(syn) {}

        uint64_t begin_capture(const Interfaces &interfaces, bool lookup_enabled) {
            std::lock_guard<std::mutex> lock(gate_);
            interfaces_ = interfaces;
            enabled_ = lookup_enabled && !interfaces.empty();
            return ++generation_;
        }

        void suspend_capture() {
            std::lock_guard<std::mutex> lock(gate_);
            enabled_ = false;
        }

        void end_capture() {
            std::lock_guard<std::mutex> lock(gate_);
            enabled_ = false;
            interfaces_.clear();
            if (stop_) stop_();
        }

        // This is a single queue item, never a cache keyed by network addresses.
        struct Pending {
            std::shared_ptr<bdw_http::SocketTuple> packet;
            std::shared_ptr<const re2match::Snapshot> rules;
            bdw::owner::Status status = bdw::owner::Status::unknown;
            uint64_t pid = 0;
            char text[256]{};
        };

        bool has_prefetch() const { return lookup_ && syn_; }

        void prepare(Pending &item, int backlog) {
            const auto &sc = *item.packet;
            if (!has_prefetch() || sc.protocol != 6 || !sc.syn_sequence || backlog > 20) return;
            std::lock_guard<std::mutex> lock(gate_);
            item.rules = re2match::instance().snapshot();
            if (!item.rules || !allowed(sc, *item.rules)) return;
            if (item.rules->allows_without_owner(sc.dst_ip, sc.dst_port)) return;
            item.status = syn_(sc.src_ip, sc.src_port, sc.dst_ip, sc.dst_port,
                               *sc.syn_sequence, item.pid, item.text);
        }

        int count = 0;

        bdw_http::SocketDetectIndex detect_packet(std::shared_ptr<bdw_http::SocketTuple> &sc, int &curr_packet_size,
                                                  bool netstat_bash_on) {
            return detect_packet(sc, curr_packet_size, netstat_bash_on, *re2match::instance().snapshot());
        }

        bdw_http::SocketDetectIndex detect_packet(std::shared_ptr<bdw_http::SocketTuple> &sc, int curr_packet_size,
                                                  bool netstat_bash_on, const re2match::Snapshot &rules,
                                                  const Pending *item = nullptr) {
            sc->pid = 0;
            sc->p_name = "unk";
            sc->p_command = "unk";
            if (netstat_bash_on && curr_packet_size <= 20) {
                const bool skip_udp = has_prefetch() && sc->protocol == 17 &&
                                      rules.allows_without_owner(sc->dst_ip, sc->dst_port);
                if (!skip_udp) identify(*sc, rules, item);
            }

            // Keep the complete owner text for process rule matching only.
            const auto program = sc->p_name.substr(0, sc->p_name.find(' '));
            char dst_string[400];
            memset(dst_string, 0, 400);

            try {
                snprintf(dst_string, 400, "%s:%d_%s", sc->dst_ip.c_str(), sc->dst_port, sc->p_name.c_str());
            }
            catch (...) {
                net_scan_logger->error(" snprintf dst_string error: {} {} {}", sc->dst_ip.c_str(), sc->dst_port,
                                       program.c_str());
            }
            if (count % 2000 == 0) {
                net_scan_logger->info(" {} == {}:{} - {} -> {}:{}", program, sc->src_ip, sc->src_port,
                                      sc->protocol, sc->dst_ip, sc->dst_port);
            }
            count++;
            const auto kind = decide_packet(rules, dst_string, sc->protocol == 6);
            switch (kind) {
                case bdw_http::SocketDetectIndex::TcpInBlack:
                    net_scan_logger->warn("tcp black list hit {}:{}", sc->dst_ip, sc->dst_port);
                    break;
                case bdw_http::SocketDetectIndex::TcpOutOfWhite:
                    net_scan_logger->warn("tcp white  list  out hit {}:{}", sc->dst_ip, sc->dst_port);
                    break;
                case bdw_http::SocketDetectIndex::UdpInBlack:
                    net_scan_logger->warn("udp black list hit {}:{}", sc->dst_ip, sc->dst_port);
                    break;
                case bdw_http::SocketDetectIndex::UdpOutOfWhite:
                    net_scan_logger->warn("udp white list out hit {}:{}", sc->dst_ip, sc->dst_port);
                    break;
                default:
                    break;
            }
            return kind;
        }

    private:
        bool allowed(const bdw_http::SocketTuple &sc, const re2match::Snapshot &rules) const {
            const auto it = interfaces_.find(sc.adapter);
            return enabled_ && rules.bpf_on && rules.netstat_bash_on && sc.adapter &&
                   sc.capture_generation == generation_ && it != interfaces_.end() &&
                   rules.if_name.count(it->second) && index_(it->second.c_str()) == sc.adapter;
        }

        // Never retry a missed SYN as a bare tuple. A newer socket could match it.
        void identify(bdw_http::SocketTuple &sc, const re2match::Snapshot &rules,
                      const Pending *item) {
            std::lock_guard<std::mutex> lock(gate_);
            char text[256]{};
            uint64_t pid = 0;
            using bdw::owner::Status;
            auto status = Status::unavailable;
            if (lookup_) {
                if (!allowed(sc, rules)) return;
                if (syn_ && sc.protocol == 6) {
                    if (!item || item->packet.get() != &sc || item->rules.get() != &rules ||
                        re2match::instance().snapshot().get() != &rules) return;
                    // A tuple-only lookup cannot distinguish a reused TCP port.
                    if (item->status != Status::found) return;
                    status = item->status;
                    pid = item->pid;
                    std::memcpy(text, item->text, sizeof(text));
                } else {
                    status = lookup_(sc.src_ip, sc.src_port, sc.dst_ip, sc.dst_port,
                                     sc.protocol, pid, text);
                }
                if (status == Status::unknown) return;
            }
            if (status == Status::unavailable) {
                text[0] = '\0';
                const int candidate = legacy_(sc, text);
                if (candidate <= 0) return;
                pid = candidate;
            }
            if (!pid || !text[0] || !std::memchr(text, '\0', sizeof(text))) return;
            sc.pid = pid;
            sc.p_name = text;
            sc.p_command = text;
        }

        Legacy legacy_;
        decltype(&bdw::owner::lookup) lookup_ = nullptr;
        decltype(&bdw::owner::stop) stop_ = nullptr;
        Index index_ = nullptr;
        decltype(&bdw::owner::lookup_syn) syn_ = nullptr;
        std::mutex gate_;
        Interfaces interfaces_;
        uint64_t generation_ = 0;
        bool enabled_ = false;
    };

    PacketFilter packetFilter;

    void from_sc_to_alert(std::shared_ptr<bdw_http::SocketTuple> &sc,
                          bdw_http::AlertReport &rep, bdw_http::SocketDetectIndex &kind) {
        rep.src_addr = (sc->src_ip);
        rep.dst_addr = (sc->dst_ip);

        rep.src_port = (sc->src_port);
        rep.dst_port = (sc->dst_port);
        rep.protocol = (sc->protocol);
        // Preserve the historical first separator, never export argv[1..].
        const auto end = sc->p_name.find(' ');
        rep.process_name = end == std::string::npos ? sc->p_name : sc->p_name.substr(0, end + 1);
        rep.detection_source = (bdw_http::DetectionSource::RealTimeNetwork);
        rep.timestamp = (sc->ts);
        rep.pid = (sc->pid);

        switch (kind) {

            case bdw_http::SocketDetectIndex::TcpInBlack:
                rep.alert_level = ("compromised");
                rep.ioc_rules_match = (5);
                rep.alert_template_category = (bdw_http::AlertTemplate::IOCsIPBlackList);
                break;
            case bdw_http::SocketDetectIndex::TcpOutOfWhite:
                rep.alert_level = ("watching");
                rep.ioc_rules_match = (6);
                rep.alert_template_category = (bdw_http::AlertTemplate::IOCsIPOutOfWhiteList);

                break;
            case bdw_http::SocketDetectIndex::UdpInBlack:
                rep.alert_level = ("compromised");
                rep.ioc_rules_match = (7);
                rep.alert_template_category = (bdw_http::AlertTemplate::IOCsIPBlackList);

                break;
            case bdw_http::SocketDetectIndex::UdpOutOfWhite:
                rep.alert_level = ("watching");
                rep.ioc_rules_match = (8);

                rep.alert_template_category = (bdw_http::AlertTemplate::IOCsIPOutOfWhiteList);

                break;
            case bdw_http::SocketDetectIndex::SCI_UNK:
                rep.alert_level = ("watching");
                net_scan_logger->error("error bdw_http::SocketDetectIndex::SCI_UNK {}:{} via{}: to {}:{}. ",
                                       sc->src_ip,
                                       sc->src_port, sc->protocol, sc->dst_ip,
                                       sc->dst_port);
                break;

            default:
                break;
        }


    }

    // One ordered handoff between the receiver FIFO and the existing rule
    // consumer. Only this worker can wait for a free slot, never the receiver.
    class OwnerStage {
        using Pending = PacketFilter::Pending;
        std::mutex gate_;
        std::condition_variable changed_;
        std::deque<Pending> ready_;
        bool done_ = false;
        std::thread worker_;

    public:
        OwnerStage(threadsafe_queue<bdw_http::SocketTuple> &packets, PacketFilter &filter)
            : worker_([this, &packets, &filter] {
                while (auto packet = packets.wait_and_pop()) {
                    std::unique_lock<std::mutex> lock(gate_);
                    changed_.wait(lock, [&] { return ready_.size() < 21; });
                    const auto backlog = static_cast<int>(ready_.size()) + packets.size();
                    lock.unlock();
                    Pending item{};
                    item.packet = std::move(packet);
                    filter.prepare(item, backlog);
                    lock.lock();
                    ready_.push_back(std::move(item));
                    changed_.notify_one();
                }
                std::lock_guard<std::mutex> lock(gate_);
                done_ = true;
                changed_.notify_one();
            }) {}

        ~OwnerStage() { worker_.join(); }

        Pending pop() {
            std::unique_lock<std::mutex> lock(gate_);
            changed_.wait(lock, [&] { return done_ || !ready_.empty(); });
            if (ready_.empty()) return {};
            auto item = std::move(ready_.front());
            ready_.pop_front();
            changed_.notify_one();
            return item;
        }

        int size() {
            std::lock_guard<std::mutex> lock(gate_);
            return static_cast<int>(ready_.size());
        }
    };

    inline void consume_socket_queue(threadsafe_queue<bdw_http::SocketTuple> &sc_queue,
                                     threadsafe_queue<bdw_http::AlertReport> &rep,
                                     std::optional<bool> fixed_lookup,
                                     PacketFilter &filter = packetFilter) {
        static bdw_queue::AlertEnqueuer enqueuer("RealTimeNetwork");
        std::optional<OwnerStage> stage;
        if (!fixed_lookup.has_value() && filter.has_prefetch()) stage.emplace(sc_queue, filter);
        while (true) {
            PacketFilter::Pending item{};
            if (stage) item = stage->pop();
            else item.packet = sc_queue.wait_and_pop();
            auto &res = item.packet;
            if (!res) {
                return;
            }
            int curr_queue_size = sc_queue.size() + (stage ? stage->size() : 0);
            const auto rules = re2match::instance().snapshot();
            auto kind = filter.detect_packet(res, curr_queue_size,
                                                   fixed_lookup.value_or(rules->netstat_bash_on), *rules, &item);
            if (kind != bdw_http::SocketDetectIndex::Normal) {
                bdw_http::AlertReport report;
                from_sc_to_alert(res, report, kind);
                enqueuer.submit(rep, std::move(report), *net_scan_logger);
            }
        }
    }
    inline void detect_sock_tuple(threadsafe_queue<bdw_http::SocketTuple> &queue,
                                  threadsafe_queue<bdw_http::AlertReport> &alerts, bool lookup) {
        consume_socket_queue(queue, alerts, lookup);
    }

    inline void detect_sock_tuple_live(threadsafe_queue<bdw_http::SocketTuple> &queue,
                                       threadsafe_queue<bdw_http::AlertReport> &alerts,
                                       PacketFilter &filter) {
        consume_socket_queue(queue, alerts, std::nullopt, filter);
    }

}

#endif //BDW_HTTP_NET_DETECT_H
