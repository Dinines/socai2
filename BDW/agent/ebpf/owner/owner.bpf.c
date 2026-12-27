// SPDX-License-Identifier: GPL-2.0
#include <linux/types.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_core_read.h>
#include <bpf/bpf_endian.h>
#include "query.h"

// CO-RE relocates these member paths against the running kernel BTF.
// The target ABI uses 64-bit inode and clock fields.
struct ns_common { unsigned int inum; };
struct net { struct ns_common ns; };
struct possible_net_t { struct net *net; };
struct sock_common {
    struct possible_net_t skc_net;
    __be32 skc_rcv_saddr, skc_daddr;
    __be16 skc_dport;
    __u16 skc_num, skc_family;
    __u8 skc_state;
};
struct sock { struct sock_common __sk_common; __u16 sk_protocol; };
struct tcp_sock { __u32 snd_una; __u64 bytes_acked; };
struct socket { struct sock *sk; };
struct inode { unsigned long i_ino; };
struct file { struct inode *f_inode; };
struct pid_namespace { struct ns_common ns; };
struct upid { int nr; struct pid_namespace *ns; };
struct pid { unsigned int level; struct upid numbers[1]; };
struct task_struct {
    struct task_struct *group_leader;
    struct pid *thread_pid;
    __u64 start_boottime, self_exec_id;
};
struct bpf_iter__task_file {
    struct bpf_iter_meta *meta;
    struct task_struct *task;
    unsigned int fd;
    struct file *file;
};

union bpf_iter_link_info {
    struct { __u32 tid, pid, pid_fd; } task;
};

struct owner_query query;

// A failed field read must not leave a partial match looking unique.
#define READ(dst, obj, field) do { \
    if (BPF_CORE_READ_INTO(&(dst), obj, field)) goto uncertain; \
} while (0)

static __always_inline struct task_struct *local_leader(
        struct task_struct *task, unsigned int *pid_ns, unsigned int *tgid) {
    struct pid *pid;
    struct pid_namespace *ns;
    unsigned int level;
    if (!task) goto uncertain;
    struct task_struct *leader;
    READ(leader, task, group_leader);
    READ(pid, leader, thread_pid);
    READ(level, pid, level);
    // numbers[] is variable-length. Use the target kernel's stride and
    // require the process's active (deepest) PID namespace to match ours.
    if (level > 32) goto uncertain;
    struct upid *local = (void *)pid + bpf_core_field_offset(struct pid, numbers)
                         + level * bpf_core_type_size(struct upid);
    READ(ns, local, ns);
    READ(*pid_ns, ns, ns.inum);
    READ(*tgid, local, nr);
    return leader;
uncertain:
    return 0;
}

SEC("iter/task_file")
int identify(struct bpf_iter__task_file *ctx)
{
    struct file *file = ctx->file;
    struct task_struct *task = ctx->task;
    if (!file) {
        query.has_pid_selector = bpf_core_field_exists(union bpf_iter_link_info, task.pid);
        query.complete = 1;
        return 0;
    }
    if (query.invalid) return 0;
    struct owner_identity hit = {};
    struct task_struct *leader = 0;
    unsigned int pid_ns = 0;
    if (query.check_tgid) {
        // Older kernels enumerate all FDs. Skip non-candidates before
        // looking at the socket, including same PID numbers in a child ns.
        if (ctx->fd != query.fd) return 0;
        leader = local_leader(task, &pid_ns, &hit.tgid);
        if (!leader || pid_ns != query.key.pid_ns || hit.tgid != query.check_tgid)
            return 0;
    }
    struct socket *socket = bpf_sock_from_file(file);
    if (!socket) return 0;

    struct sock *sk;
    __u16 family;
    READ(sk, socket, sk);
    if (!sk) return 0;
    READ(family, sk, __sk_common.skc_family);
    if (family != 2) return 0; // AF_INET

    struct owner_key endpoint = {};
    struct net *net;
    READ(endpoint.src_port, sk, __sk_common.skc_num);
    if (endpoint.src_port != query.key.src_port) return 0;
    READ(endpoint.dst_port, sk, __sk_common.skc_dport);
    endpoint.dst_port = bpf_ntohs(endpoint.dst_port);
    READ(endpoint.src, sk, __sk_common.skc_rcv_saddr);
    READ(endpoint.dst, sk, __sk_common.skc_daddr);
    READ(endpoint.protocol, sk, sk_protocol);
    READ(net, sk, __sk_common.skc_net.net);
    READ(endpoint.net_ns, net, ns.inum);
    if (!same_endpoint(&endpoint, &query.key)) return 0;

    __u8 state;
    READ(state, sk, __sk_common.skc_state);
    // Connected UDP or active TCP (established, SYN_SENT or SYN_RECV).
    if (state != 1 && !(endpoint.protocol == 6 && (state == 2 || state == 3)))
        goto uncertain;

    // Both scans must still identify this SYN, even if the endpoint has
    // already been rebound. bytes_acked includes the active opener's SYN.
    if (query.key.check_syn) {
        __u32 una;
        __u64 acked;
        if (endpoint.protocol != 6) goto uncertain;
        READ(una, (struct tcp_sock *)sk, snd_una);
        READ(acked, (struct tcp_sock *)sk, bytes_acked);
        if (una - (__u32)acked != query.key.syn_sequence) goto uncertain;
    }

    struct inode *inode;
    if (!query.check_tgid) {
        leader = local_leader(task, &pid_ns, &hit.tgid);
        if (!leader) goto uncertain;
    }
    READ(hit.start_ns, leader, start_boottime);
    READ(hit.exec_id, leader, self_exec_id);
    READ(inode, file, f_inode);
    READ(hit.inode, inode, i_ino);
    if (!query.hit.tgid) query.fd = ctx->fd;
    consider(&query, &hit, pid_ns);
    return 0;
uncertain:
    query.invalid = 1;
    return 0;
}
char LICENSE[] SEC("license") = "GPL";
