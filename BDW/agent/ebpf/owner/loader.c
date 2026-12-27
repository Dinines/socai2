// Kept in C for older UAPI headers that predate libbpf's link declarations.
enum bpf_link_type;
#include <bpf/bpf.h>
#include <unistd.h>
#include <errno.h>
#include "query.h"
#include "owner.skel.h"

// Serialized by the owner's gate. An iterator link does no work on its own.
static struct bdw_owner_bpf *program;
static struct bpf_link *all;
static int attempted;
static int no_pid_selector;

void bdw_owner_reset(void) {
    bpf_link__destroy(all);
    bdw_owner_bpf__destroy(program);
    program = NULL;
    all = NULL;
    attempted = 0;
    no_pid_selector = 0;
}

int bdw_owner_start(void) {
    if (!attempted) {
        attempted = 1;
        program = bdw_owner_bpf__open_and_load();
        if (program && program->bss)
            all = bpf_program__attach_iter(program->progs.identify, NULL);
        if (!all) {
            bdw_owner_bpf__destroy(program);
            program = NULL;
        }
    }
    return all != NULL;
}

int bdw_owner_scan(struct owner_query *q, unsigned int tgid) {
    struct bpf_link *link = all;
    if (!link) return 0;
    if (tgid != q->check_tgid) return 0;
    if (tgid && !no_pid_selector) {
        // UAPI bpf_iter_link_info.task; older headers only forward declare
        // this union. The task selector has three u32 fields in ABI order.
        struct { __u32 tid, pid, pid_fd; } task = {0, tgid, 0};
        struct bpf_iter_attach_opts opts = {
            .sz = sizeof(opts),
            .link_info = (union bpf_iter_link_info *)&task,
            .link_info_len = sizeof(task),
        };
        link = bpf_program__attach_iter(program->progs.identify, &opts);
        if (!link) {
            // Older task_file iterators reject the task selector. The same
            // CO-RE program can still narrow by FD and namespaced TGID.
            if (errno != E2BIG && errno != EINVAL && errno != EOPNOTSUPP) return 0;
            no_pid_selector = 1;
            link = all;
        }
    }
    program->bss->query = *q;
    int fd = bpf_iter_create(bpf_link__fd(link));
    if (fd < 0) {
        if (link != all) bpf_link__destroy(link);
        program->bss->query = (struct owner_query){0};
        return 0;
    }
    // No rows are emitted. Only EOF with the final callback proves completion.
    char unused;
    ssize_t n = read(fd, &unused, 1);
    close(fd);
    if (link != all) bpf_link__destroy(link);
    if (!n) {
        *q = program->bss->query;
        if (q->complete && !q->has_pid_selector) no_pid_selector = 1;
    }
    program->bss->query = (struct owner_query){0};
    return 1;
}
