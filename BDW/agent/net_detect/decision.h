#ifndef BDW_HTTP_NET_DECISION_H
#define BDW_HTTP_NET_DECISION_H

#include <string>
#include "re2match.h"
#include "http_stru.h"

namespace net_hs_scanner {
    inline bdw_http::SocketDetectIndex decide_packet(const re2match::Snapshot &rules,
                                                     const std::string &line, bool tcp) {
        using bdw_http::SocketDetectIndex;
        if (rules.checkNetBlack(line)) {
            return tcp ? SocketDetectIndex::TcpInBlack : SocketDetectIndex::UdpInBlack;
        }
        if (!rules.checkNetWhite(line)) {
            return tcp ? SocketDetectIndex::TcpOutOfWhite : SocketDetectIndex::UdpOutOfWhite;
        }
        return SocketDetectIndex::Normal;
    }
}

#endif // BDW_HTTP_NET_DECISION_H
