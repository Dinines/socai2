#pragma once

// Seven characters plus NUL, tested only on the collector thread.
#define BDW_NETWORK_SCOPE "bdw-net"
#define BDW_PERIODIC_SCOPE "bdw-per"
#define BDW_INVESTIGATION_SCOPE "bdw-lst"

enum bdw_origin { BDW_EXTERNAL, BDW_CLIENT_NET, BDW_SCHEDULER, BDW_SUPERVISOR };

struct bdw_exec_identity {
    unsigned int pid;
    unsigned long long started_ns;
};

struct bdw_exec_meta {
    unsigned long long time_ns;
    struct bdw_exec_identity chain[5];
    char image[256];
};

// Private ring ABI. Only the first size argument bytes belong to this event.
struct bdw_exec_record {
    struct bdw_exec_meta meta;
    // These fields identify a candidate internal collector, not the new image.
    unsigned long long started_ns;
    unsigned int pid;
    unsigned int origin;
    unsigned int size;
    char args[4096];
};
