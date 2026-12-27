#pragma once
#include "exec_record.h"
#include <cerrno>
#include <sys/prctl.h>

namespace bdw_exec {
// A transient hint on the calling thread only. The consumer must authenticate
// the instance separately. fork inherits the hint, exec resets it.
class CollectionScope {
    char previous_[16]{};
    bool active_ = false;
public:
    explicit CollectionScope(const char *tag) noexcept {
        const int saved = errno;
        active_ = tag && prctl(PR_GET_NAME, previous_, 0UL, 0UL, 0UL) == 0 &&
                  prctl(PR_SET_NAME, tag, 0UL, 0UL, 0UL) == 0;
        errno = saved;
    }
    ~CollectionScope() {
        const int saved = errno;
        if (active_) prctl(PR_SET_NAME, previous_, 0UL, 0UL, 0UL);
        errno = saved;
    }
    CollectionScope(const CollectionScope &) = delete;
    CollectionScope &operator=(const CollectionScope &) = delete;
};
}
