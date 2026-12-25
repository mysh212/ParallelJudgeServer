#include <errno.h>
#include <seccomp.h>
#include <linux/sched.h>

#include "thread_only.h"
#include "../runner.h"


int allow_threads_only(scmp_filter_ctx ctx, bool default_kill) {
    // Every rule here applies to clone(flags, ...). pthread_create always sets CLONE_THREAD, fork never does.
    if (default_kill) {
        if (seccomp_rule_add(ctx, SCMP_ACT_ALLOW, SCMP_SYS(clone), 1,
                             SCMP_A0(SCMP_CMP_MASKED_EQ, CLONE_THREAD, CLONE_THREAD)) != 0) {
            return LOAD_SECCOMP_FAILED;
        }
    } else {
        if (seccomp_rule_add(ctx, SCMP_ACT_KILL_PROCESS, SCMP_SYS(clone), 1,
                             SCMP_A0(SCMP_CMP_MASKED_EQ, CLONE_THREAD, 0)) != 0) {
            return LOAD_SECCOMP_FAILED;
        }
    }
#ifdef __SNR_clone3
    // clone3 passes its flags in memory, where seccomp can not check them.
    // Pretend the kernel does not support it, then libc falls back to clone.
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(ENOSYS), SCMP_SYS(clone3), 0) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
#endif
    return SUCCESS;
}
