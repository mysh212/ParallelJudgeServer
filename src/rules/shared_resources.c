#define _GNU_SOURCE
#include <errno.h>
#include <seccomp.h>
#include <sys/mman.h>

#include "shared_resources.h"
#include "../runner.h"


int deny_shared_resources(scmp_filter_ctx ctx) {
    // System V and POSIX IPC objects outlive the program, another submission could read them.
    // io_uring can open files and sockets without the system calls that are filtered by the other rules.
    // Report an error instead of killing, because runtimes may only probe what is available.
    int denied[] = {SCMP_SYS(shmget), SCMP_SYS(msgget), SCMP_SYS(semget), SCMP_SYS(mq_open)};
    for (size_t i = 0; i < sizeof(denied) / sizeof(int); i++) {
        if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EPERM), denied[i], 0) != 0) {
            return LOAD_SECCOMP_FAILED;
        }
    }
    // A thread that called ptrace(PTRACE_TRACEME) stays a zombie until the judger waits for this thread. The kernel
    // does not report the end of the program before that, so the judger would wait forever.
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EPERM), SCMP_SYS(ptrace), 0) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
    // The memory of a memfd that is not mapped does not count as memory of the program.
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(ENOSYS), SCMP_SYS(io_uring_setup), 0) != 0 ||
        seccomp_rule_add(ctx, SCMP_ACT_ERRNO(ENOSYS), SCMP_SYS(memfd_create), 0) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
    return SUCCESS;
}


int deny_shared_anonymous_memory(scmp_filter_ctx ctx) {
    // madvise(MADV_DONTNEED) removes it from the resident memory of the program, but does not free it
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EPERM), SCMP_SYS(mmap), 1,
                         SCMP_A3(SCMP_CMP_MASKED_EQ, MAP_SHARED | MAP_ANONYMOUS, MAP_SHARED | MAP_ANONYMOUS)) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
    return SUCCESS;
}


int deny_other_ways_to_write(scmp_filter_ctx ctx) {
    // creat always writes, openat2 passes its flags in memory where seccomp can not check them
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EACCES), SCMP_SYS(creat), 0) != 0 ||
        seccomp_rule_add(ctx, SCMP_ACT_ERRNO(ENOSYS), SCMP_SYS(openat2), 0) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
    return SUCCESS;
}
