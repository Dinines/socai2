// SPDX-License-Identifier: GPL-2.0
#include <linux/types.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_core_read.h>
#include "exec_record.h"

// CO-RE paths for Linux x86_64. Build headers can predate ring buffers.
struct ns_common { unsigned int inum; };
struct mnt_namespace { struct ns_common ns; };
struct pid_namespace { struct ns_common ns; };
struct upid { int nr; struct pid_namespace *ns; };
struct pid { unsigned int level; struct upid numbers[1]; };
struct nsproxy { struct mnt_namespace *mnt_ns; };
struct qstr { unsigned int len; const unsigned char *name; };
struct dentry { struct qstr d_name; };
struct path { struct dentry *dentry; };
struct file { struct path f_path; };
struct mm_struct { unsigned long arg_start, arg_end; struct file *exe_file; };
struct task_struct {
    struct nsproxy *nsproxy;
    struct pid *thread_pid;
    struct mm_struct *mm;
    struct task_struct *real_parent, *group_leader;
    __u64 start_boottime, start_time, self_exec_id;
    char comm[16];
};

enum { BPF_MAP_TYPE_RINGBUF = 27 };
struct {
    __uint(type, BPF_MAP_TYPE_RINGBUF);
    __uint(max_entries, 1 << 20);
} events SEC(".maps");

const volatile unsigned int mount_inum;
const volatile unsigned int pid_inum;
// Writable so the verifier checks the full path even in probe mode.
volatile unsigned int enabled;

// A nested PID namespace can share the same mount tree. Check the active
// namespace (the last upid), not the namespace used for future children.
static __always_inline int local_tid(struct task_struct *task)
{
    unsigned int inum;
    struct pid *pid;
    struct pid_namespace *active;
    unsigned int level;
    if (BPF_CORE_READ_INTO(&pid, task, thread_pid) || !pid ||
        BPF_CORE_READ_INTO(&level, pid, level) || level > 32)
        return 0;
    struct upid *local = (void *)pid + bpf_core_field_offset(struct pid, numbers)
                         + level * bpf_core_type_size(struct upid);
    int tid;
    if (BPF_CORE_READ_INTO(&active, local, ns) || !active ||
        BPF_CORE_READ_INTO(&inum, active, ns.inum) || !inum || inum != pid_inum ||
        BPF_CORE_READ_INTO(&tid, local, nr) || tid <= 0)
        return 0;
    return tid;
}

static __always_inline int scope(struct task_struct *task)
{
    __u64 tag, expected;
    if (bpf_core_read(&tag, sizeof(tag), &task->comm)) return 0;
    __builtin_memcpy(&expected, BDW_NETWORK_SCOPE, sizeof(expected));
    if (tag == expected) return BDW_CLIENT_NET;
    __builtin_memcpy(&expected, BDW_PERIODIC_SCOPE, sizeof(expected));
    if (tag == expected) return BDW_SCHEDULER;
    __builtin_memcpy(&expected, BDW_INVESTIGATION_SCOPE, sizeof(expected));
    if (tag == expected) return BDW_SUPERVISOR;
    return 0;
}

// Only the executable's directory entry is needed. argv[0] is supplied by
// the caller, and comm can be both shortened and unrelated to the image.
static __always_inline void read_image(struct mm_struct *mm, struct bdw_exec_meta *meta)
{
    struct file *exe;
    struct dentry *entry;
    const unsigned char *name;
    unsigned int len;
    if (BPF_CORE_READ_INTO(&exe, mm, exe_file) || !exe ||
        BPF_CORE_READ_INTO(&entry, exe, f_path.dentry) || !entry ||
        BPF_CORE_READ_INTO(&len, entry, d_name.len) || !len ||
        len >= sizeof(meta->image) ||
        BPF_CORE_READ_INTO(&name, entry, d_name.name) || !name) return;
    long n = bpf_probe_read_kernel_str(meta->image, sizeof(meta->image), name);
    if (n != (long)len + 1) meta->image[0] = '\0';
}

// A non-leader thread may have spawned the child. Follow real_parent but
// always identify the process by the namespace-local TGID and leader start.
static __noinline int process_identity(struct task_struct *task, struct bdw_exec_identity *id)
{
    struct task_struct *leader;
    __u64 started;
    if (BPF_CORE_READ_INTO(&leader, task, group_leader) || !leader) return 0;
    int pid = local_tid(leader);
    // start_time uses CLOCK_MONOTONIC like the exec timestamp. The independent
    // collector PID lock check below still needs start_boottime for /proc.
    if (!pid || BPF_CORE_READ_INTO(&started, leader, start_time) || !started)
        return 0;
    id->pid = pid;
    id->started_ns = started;
    return 1;
}

static __always_inline void read_chain(struct task_struct *task, struct bdw_exec_meta *meta)
{
    if (!process_identity(task, &meta->chain[0])) return;
#pragma unroll
    for (int i = 1; i < 5; ++i) {
        struct task_struct *parent;
        if (BPF_CORE_READ_INTO(&parent, task, real_parent) || !parent || parent == task ||
            !process_identity(parent, &meta->chain[i])) return;
        task = parent;
    }
}

// Mark a *candidate* only. No event is suppressed by kernel names or arguments.
// The only relevant paths are a collector starting sh, and sh executing a
// command directly or spawning one pipeline stage. No recursive ancestry.
static __always_inline void identify_collector(struct task_struct *task,
                                               struct bdw_exec_record *out)
{
    struct task_struct *parent, *owner, *leader;
    if (BPF_CORE_READ_INTO(&parent, task, real_parent) || !parent || !local_tid(parent)) return;
    owner = parent;
    int kind = scope(parent);
    if (!kind) {
        if (BPF_CORE_READ_INTO(&owner, parent, real_parent) || !owner || !local_tid(owner)) return;
        kind = scope(owner);
        if (!kind) return;
    }
    __u64 base, current, via;
    if (BPF_CORE_READ_INTO(&base, owner, self_exec_id) ||
        BPF_CORE_READ_INTO(&current, task, self_exec_id) ||
        (current != base + 1 && current != base + 2)) return;
    if (owner != parent && (BPF_CORE_READ_INTO(&via, parent, self_exec_id) ||
                            via != base + 1 || current != via + 1)) return;

    if (kind == BDW_SUPERVISOR) {
        // The investigation supervisor is a fork of the marked scheduler
        // thread. Require that exact executable file object on both sides.
        struct task_struct *scheduler;
        struct file *supervisor_exe, *scheduler_exe;
        if (BPF_CORE_READ_INTO(&scheduler, owner, real_parent) || !scheduler ||
            !local_tid(scheduler) || scope(scheduler) != kind ||
            BPF_CORE_READ_INTO(&supervisor_exe, owner, mm, exe_file) || !supervisor_exe ||
            BPF_CORE_READ_INTO(&scheduler_exe, scheduler, mm, exe_file) ||
            scheduler_exe != supervisor_exe) return;
        owner = scheduler;
        kind = BDW_SCHEDULER;
    }
    if (BPF_CORE_READ_INTO(&leader, owner, group_leader) || !leader) return;
    int pid = local_tid(leader);
    __u64 started;
    if (!pid || BPF_CORE_READ_INTO(&started, leader, start_boottime) || !started) return;
    out->pid = pid;
    out->started_ns = started;
    out->origin = kind;
}

SEC("raw_tp/sched_process_exec")
int bdw_on_exec(void *ctx)
{
    if (!enabled) return 0;
    __u64 time_ns = bpf_ktime_get_ns();
    struct task_struct *task = (void *)bpf_get_current_task();
    struct nsproxy *proxy;
    struct mnt_namespace *mnt;
    unsigned int inum;
    if (BPF_CORE_READ_INTO(&proxy, task, nsproxy) || !proxy ||
        BPF_CORE_READ_INTO(&mnt, proxy, mnt_ns) || !mnt ||
        BPF_CORE_READ_INTO(&inum, mnt, ns.inum) || !inum || inum != mount_inum ||
        !local_tid(task))
        return 0;

    // The new image is already installed. Never extend a read past arg_end.
    struct mm_struct *mm;
    unsigned long start, end;
    struct bdw_exec_record *record;
    if (BPF_CORE_READ_INTO(&mm, task, mm) || !mm ||
        BPF_CORE_READ_INTO(&start, mm, arg_start) || !start ||
        BPF_CORE_READ_INTO(&end, mm, arg_end) || end <= start)
        return 0;
    unsigned long len = end - start;
    if (len == 0 || len > sizeof(record->args)) return 0;
    record = bpf_ringbuf_reserve(&events, sizeof(*record), 0);
    if (!record) return 0;
    if (bpf_probe_read_user(record->args, len, (const void *)start)) {
        bpf_ringbuf_discard(record, 0);
        return 0;
    }
    record->size = len;
    record->pid = 0;
    record->started_ns = 0;
    record->origin = BDW_EXTERNAL;
    identify_collector(task, record);
    // A reused ring slot must never supply an ancestor or name from a
    // previous execution. Missing metadata does not invalidate complete argv.
    __builtin_memset(&record->meta, 0, sizeof(record->meta));
    record->meta.time_ns = time_ns;
    read_image(mm, &record->meta);
    read_chain(task, &record->meta);
    bpf_ringbuf_submit(record, 0);
    return 0;
}

char LICENSE[] SEC("license") = "GPL";
