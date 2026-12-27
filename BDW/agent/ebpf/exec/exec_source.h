#pragma once
#include <stddef.h>
#include "exec_record.h"

#ifdef __cplusplus
extern "C" {
#endif

struct bdw_exec_source;

// Nonzero probe_only checks the complete setup with event collection disabled.
// Returns NULL on failure. Close a successful probe just like a running source.
struct bdw_exec_source *bdw_exec_open(int probe_only);

// Single consumer. Both pointers are borrowed only for this call. Never retain
// or log argv (its length includes the last NUL). Copy needed metadata by value.
// time_ns is monotonic. chain starts at the executing process and ends at the
// first zero entry or its fourth ancestor. started_ns is monotonic process start time,
// not an event timestamp. An empty image means the basename was unavailable.
// Do not poll or close from the callback.
// Returns consumed records, zero on timeout or interruption, negative on error.
int bdw_exec_poll(struct bdw_exec_source *source, int timeout_ms,
                  void (*fn)(const char *nul_delimited_args, size_t n,
                             const struct bdw_exec_meta *meta, void *user),
                  void *user);
void bdw_exec_close(struct bdw_exec_source *source);

#ifdef __cplusplus
}
#endif
