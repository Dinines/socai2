#include "exec_source.h"
#include <errno.h>

#ifdef BDW_EXEC_BPF
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
// The offline build's Linux UAPI may predate libbpf's link declarations.
enum bpf_link_type;
#include "exec.skel.h"
#include "exec_record.h"
#include "collector_identity.h"

struct bdw_exec_source {
    int namespace_fd;
    struct bdw_exec_bpf *object;
    struct ring_buffer *ring;
    void (*fn)(const char *, size_t, const struct bdw_exec_meta *, void *);
    void *user;
};

static int consume(void *ctx, void *data, size_t bytes)
{
    struct bdw_exec_source *source = ctx;
    const struct bdw_exec_record *record = data;
    if (bytes != sizeof(*record) || !source->fn) return 0;
    unsigned int n = record->size;
    if (n && n <= sizeof(record->args) && record->args[n - 1] == '\0' &&
        !verified_collection(record))
        source->fn(record->args, n, &record->meta, source->user);
    return 0;
}

void bdw_exec_close(struct bdw_exec_source *source)
{
    if (!source) return;
    if (source->object) bdw_exec_bpf__detach(source->object);
    if (source->ring) ring_buffer__free(source->ring);
    bdw_exec_bpf__destroy(source->object);
    if (source->namespace_fd >= 0) close(source->namespace_fd);
    free(source);
}

struct bdw_exec_source *bdw_exec_open(int probe_only)
{
    struct bdw_exec_source *source = calloc(1, sizeof(*source));
    if (!source) return NULL;
    source->namespace_fd = -1;
    // Reject a procfs showing an ancestor's PID 1 before opening its mount ns.
    struct stat self_pid, init_pid, mount;
    if (stat("/proc/thread-self/ns/pid", &self_pid) ||
        stat("/proc/1/ns/pid", &init_pid)) goto fail;
    if (!self_pid.st_ino || self_pid.st_ino > UINT_MAX ||
        self_pid.st_dev != init_pid.st_dev || self_pid.st_ino != init_pid.st_ino) {
        errno = EXDEV;
        goto fail;
    }
    // PrivateTmp may isolate the service. Use only this PID namespace's init
    // mount tree and keep it alive so the inode cannot be recycled.
    source->namespace_fd = open("/proc/1/ns/mnt", O_RDONLY | O_CLOEXEC);
    if (source->namespace_fd < 0 || fstat(source->namespace_fd, &mount)) goto fail;
    if (!mount.st_ino || mount.st_ino > UINT_MAX || mount.st_dev != init_pid.st_dev) {
        errno = EXDEV;
        goto fail;
    }
    struct bdw_exec_bpf *obj = bdw_exec_bpf__open();
    if (!obj) goto fail;
    source->object = obj;
    if (!obj->rodata || !obj->bss) {
        errno = ENOTSUP;
        goto fail;
    }
    obj->rodata->mount_inum = (unsigned int)mount.st_ino;
    obj->rodata->pid_inum = (unsigned int)self_pid.st_ino;
    if (bdw_exec_bpf__load(obj)) goto fail;
    struct ring_buffer *ring = ring_buffer__new(bpf_map__fd(obj->maps.events),
                                                consume, source, NULL);
    if (!ring || libbpf_get_error(ring)) goto fail;
    source->ring = ring;
    if (bdw_exec_bpf__attach(obj)) goto fail;
    if (!probe_only) obj->bss->enabled = 1;
    return source;

fail: {
        int saved = errno;
        bdw_exec_close(source);
        errno = saved ? saved : EIO;
        return NULL;
    }
}

int bdw_exec_poll(struct bdw_exec_source *source, int timeout_ms,
                  void (*fn)(const char *, size_t, const struct bdw_exec_meta *, void *),
                  void *user)
{
    if (!source || !fn || !source->object->bss->enabled) return -EINVAL;
    if (source->fn) return -EBUSY;
    source->fn = fn;
    source->user = user;
    int rc = ring_buffer__poll(source->ring, timeout_ms);
    source->fn = NULL;
    source->user = NULL;
    return rc == -EINTR ? 0 : rc;
}

#else

struct bdw_exec_source *bdw_exec_open(int probe_only)
{
    (void)probe_only;
    errno = ENOTSUP;
    return NULL;
}

int bdw_exec_poll(struct bdw_exec_source *source, int timeout_ms,
                  void (*fn)(const char *, size_t, const struct bdw_exec_meta *, void *),
                  void *user)
{
    (void)source;
    (void)timeout_ms;
    (void)fn;
    (void)user;
    return -ENOTSUP;
}

void bdw_exec_close(struct bdw_exec_source *source)
{
    (void)source;
}
#endif
