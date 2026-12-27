#pragma once

// Only marked candidate events pay for these checks. Do not cache S's PID:
// it may start later than C or restart independently.
static int holder(int fd, pid_t pid)
{
    struct flock lock = { .l_type = F_RDLCK, .l_whence = SEEK_SET };
    return fcntl(fd, F_GETLK, &lock) == 0 && lock.l_type == F_WRLCK &&
           lock.l_pid == pid && lock.l_start == 0 && lock.l_len == 0;
}

// Field 22 of /proc/<pid>/stat identifies the group leader at clock-tick
// precision. Read only its process metadata, never cmdline or environ.
static int same_start(int proc, unsigned long long started_ns)
{
    long hz = sysconf(_SC_CLK_TCK);
    if (hz <= 0 || 1000000000L % hz != 0) return 0;
    int fd = openat(proc, "stat", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return 0;
    char fields[1024];
    ssize_t n = read(fd, fields, sizeof(fields) - 1);
    close(fd);
    if (n <= 0) return 0;
    fields[n] = '\0';
    char *p = strrchr(fields, ')');
    if (!p || p[1] != ' ') return 0;
    p += 2;
    for (int field = 3; field < 22; ++field) {
        p = strchr(p, ' ');
        if (!p) return 0;
        ++p;
    }
    char *end;
    unsigned long long start = strtoull(p, &end, 10);
    return end > p && *end == ' ' && start == started_ns / (1000000000L / hz);
}

static int scheduler_executable(int proc)
{
    char path[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", path, sizeof(path));
    if (n <= 0 || (size_t)n >= sizeof(path)) return 0;
    path[n] = '\0';
    char *name = strrchr(path, '/');
    if (!name || strcmp(name, "/bdw_client") != 0) return 0;
    // The sibling name is shorter than the verified suffix.
    memcpy(name, "/bdw_sch", sizeof("/bdw_sch"));
    struct stat client, sibling, image;
    return !stat("/proc/self/exe", &client) && !lstat(path, &sibling) &&
           S_ISREG(sibling.st_mode) && sibling.st_uid == client.st_uid &&
           !(sibling.st_mode & (S_IWGRP | S_IWOTH)) &&
           !fstatat(proc, "exe", &image, 0) &&
           sibling.st_dev == image.st_dev && sibling.st_ino == image.st_ino;
}

static int verified_collection(const struct bdw_exec_record *record)
{
    if (!record->pid || record->pid > INT_MAX || !record->started_ns) return 0;
    pid_t pid = (pid_t)record->pid;
    // This source is owned by C itself. Another copy of its executable does
    // not qualify. No other living process can have this PID in our namespace.
    if (record->origin == BDW_CLIENT_NET) return pid == getpid();
    if (record->origin != BDW_SCHEDULER || pid == getpid()) return 0;
    int lock = open("/var/run/bdw_sch.pid", O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (lock < 0) return 0;
    int verified = 0;
    struct stat st;
    if (!fstat(lock, &st) && S_ISREG(st.st_mode) && holder(lock, pid)) {
        char path[48];
        snprintf(path, sizeof(path), "/proc/%u", record->pid);
        int proc = open(path, O_DIRECTORY | O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
        if (proc >= 0) {
            verified = same_start(proc, record->started_ns) &&
                       scheduler_executable(proc) && holder(lock, pid);
            close(proc);
        }
    }
    close(lock);
    return verified;
}
