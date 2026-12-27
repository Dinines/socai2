#pragma once

// Shared by the CO-RE iterator and userspace. Addresses are in wire order,
// ports in host order. No process text is read or copied by the iterator.
struct owner_key {
    unsigned int src, dst, net_ns, pid_ns;
    unsigned short src_port, dst_port, protocol;
    unsigned int check_syn, syn_sequence;
};

struct owner_identity {
    unsigned long long start_ns, exec_id, inode;
    unsigned int tgid;
};

struct owner_query {
    struct owner_key key;
    struct owner_identity hit;
    unsigned int invalid, complete;
    unsigned int fd, check_tgid, has_pid_selector;
};

static inline int same_holder(const struct owner_identity *a, const struct owner_identity *b) {
    return a->tgid == b->tgid && a->start_ns == b->start_ns &&
           a->exec_id == b->exec_id && a->inode == b->inode;
}

static inline int same_endpoint(const struct owner_key *a, const struct owner_key *b) {
    return a->src == b->src && a->dst == b->dst && a->net_ns == b->net_ns &&
           a->src_port == b->src_port && a->dst_port == b->dst_port &&
           a->protocol == b->protocol;
}

// Multiple descriptors for the same socket in one process are a single hit.
// Any other candidate, even one we cannot identify, invalidates attribution.
static inline void consider(struct owner_query *q, const struct owner_identity *candidate,
                            unsigned int pid_ns) {
    if (!candidate->tgid || !candidate->start_ns || !candidate->inode ||
        pid_ns != q->key.pid_ns || (q->hit.tgid && !same_holder(&q->hit, candidate))) {
        q->invalid = 1;
        return;
    }
    q->hit = *candidate;
}
