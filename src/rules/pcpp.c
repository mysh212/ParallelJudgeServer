#define _GNU_SOURCE
#include <stdio.h>
#include <errno.h>
#include <seccomp.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <stdbool.h>

#include "../runner.h"
#include "thread_only.h"


static int _pcpp_seccomp_rules(struct config *_config, bool allow_write_file) {
    int syscalls_whitelist[] = {
        SCMP_SYS(access),
        SCMP_SYS(arch_prctl),
        SCMP_SYS(brk),
        SCMP_SYS(clock_gettime),
        SCMP_SYS(clock_nanosleep),
        SCMP_SYS(close),
        SCMP_SYS(exit),
        SCMP_SYS(exit_group),
        SCMP_SYS(faccessat),
        SCMP_SYS(fstat),
        SCMP_SYS(futex),
        // abort needs it for tgkill
        SCMP_SYS(getpid),
        SCMP_SYS(getrandom),
        // only a system call if the clock of the host can not be read without one
        SCMP_SYS(gettimeofday),
        SCMP_SYS(gettid),
        SCMP_SYS(lseek),
        SCMP_SYS(madvise),
        SCMP_SYS(mprotect),
        // realloc of large blocks
        SCMP_SYS(mremap),
        SCMP_SYS(munmap),
        SCMP_SYS(nanosleep),
        SCMP_SYS(newfstatat),
        // istream::readsome and in_avail
        SCMP_SYS(poll),
        SCMP_SYS(ppoll),
        SCMP_SYS(pread64),
        SCMP_SYS(read),
        SCMP_SYS(readlink),
        // glibc reads /proc/self/exe with it when a static program starts
        SCMP_SYS(readlinkat),
        SCMP_SYS(readv),
        SCMP_SYS(rseq),
        SCMP_SYS(rt_sigaction),
        SCMP_SYS(rt_sigprocmask),
        SCMP_SYS(rt_sigreturn),
        SCMP_SYS(sched_getaffinity),
        SCMP_SYS(sched_yield),
        SCMP_SYS(set_robust_list),
        SCMP_SYS(set_tid_address),
        SCMP_SYS(sysinfo),
        SCMP_SYS(tgkill),
        SCMP_SYS(uname),
        SCMP_SYS(write),
        SCMP_SYS(writev)
    };

    int syscalls_whitelist_length = sizeof(syscalls_whitelist) / sizeof(int);
    scmp_filter_ctx ctx = NULL;

    ctx = seccomp_init(SCMP_ACT_KILL_PROCESS);
    if (!ctx) {
        return LOAD_SECCOMP_FAILED;
    }

    for (int i = 0; i < syscalls_whitelist_length; i++) {
        if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, syscalls_whitelist[i], 0) != 0) {
            return LOAD_SECCOMP_FAILED;
        }
    }

    // the same as in c_cpp, for isatty: tell programs that nothing is a terminal
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(ENOTTY), SCMP_SYS(ioctl), 0) != 0) {
        return LOAD_SECCOMP_FAILED;
    }

    // everything but shared anonymous memory, see deny_shared_anonymous_memory
    if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(mmap), 1, SCMP_A3(SCMP_CMP_MASKED_EQ, MAP_ANONYMOUS, 0)) != 0 ||
        seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(mmap), 1, SCMP_A3(SCMP_CMP_MASKED_EQ, MAP_SHARED, 0)) != 0) {
        return LOAD_SECCOMP_FAILED;
    }

    // OpenMP needs threads
    if (allow_threads_only(ctx, true) != SUCCESS) {
        return LOAD_SECCOMP_FAILED;
    }

    // only its own limits, not those of other processes of the same user
    if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(prlimit64), 1, SCMP_A0(SCMP_CMP_EQ, 0)) != 0) {
        return LOAD_SECCOMP_FAILED;
    }

    // extra rule for execve
    if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(execve), 1, SCMP_A0(SCMP_CMP_EQ, (scmp_datum_t)(_config->exe_path))) != 0) {
        return LOAD_SECCOMP_FAILED;
    }

    if (allow_write_file) {
        int file_io_syscalls[] = {SCMP_SYS(open), SCMP_SYS(openat), SCMP_SYS(dup), SCMP_SYS(dup2), SCMP_SYS(dup3)};
        for (size_t i = 0; i < sizeof(file_io_syscalls) / sizeof(int); i++) {
            if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, file_io_syscalls[i], 0) != 0) {
                return LOAD_SECCOMP_FAILED;
            }
        }
    } else {
        // do not allow "w" and "rw", or creating files
        if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(open), 1, SCMP_CMP(1, SCMP_CMP_MASKED_EQ, O_WRONLY | O_RDWR | O_CREAT, 0)) != 0) {
            return LOAD_SECCOMP_FAILED;
        }
        if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(openat), 1, SCMP_CMP(2, SCMP_CMP_MASKED_EQ, O_WRONLY | O_RDWR | O_CREAT, 0)) != 0) {
            return LOAD_SECCOMP_FAILED;
        }
    }

    if (seccomp_load(ctx) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
    seccomp_release(ctx);
    return 0;
}


int pcpp_seccomp_rules(struct config *_config) {
    return _pcpp_seccomp_rules(_config, false);
}


int pcpp_file_io_seccomp_rules(struct config *_config) {
    return _pcpp_seccomp_rules(_config, true);
}
