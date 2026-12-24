#include <stdio.h>
#include <seccomp.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <errno.h>

#include "../runner.h"
#include "thread_only.h"
#include "shared_resources.h"


static int _node_seccomp_rules(uint32_t socket_action) {
    int syscalls_blacklist[] = {SCMP_SYS(fork), SCMP_SYS(vfork),
                                SCMP_SYS(kill), 
#ifdef __NR_execveat
                                SCMP_SYS(execveat)
#endif
                               };
    int syscalls_blacklist_length = sizeof(syscalls_blacklist) / sizeof(int);
    scmp_filter_ctx ctx = NULL;
    // load seccomp rules
    ctx = seccomp_init(SCMP_ACT_ALLOW);
    if (!ctx) {
        return LOAD_SECCOMP_FAILED;
    }
    for (int i = 0; i < syscalls_blacklist_length; i++) {
        if (seccomp_rule_add(ctx, SCMP_ACT_KILL_PROCESS, syscalls_blacklist[i], 0) != 0) {
            return LOAD_SECCOMP_FAILED;
        }
    }
    if (seccomp_rule_add(ctx, socket_action, SCMP_SYS(socket), 0) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
    if (deny_shared_resources(ctx) != SUCCESS) {
        return LOAD_SECCOMP_FAILED;
    }
    if (allow_threads_only(ctx, false) != SUCCESS) {
        return LOAD_SECCOMP_FAILED;
    }
    if (seccomp_load(ctx) != 0) {
        return LOAD_SECCOMP_FAILED;
    }
    seccomp_release(ctx);
    return 0;
}


int node_seccomp_rules(struct config *_config) {
    return _node_seccomp_rules(SCMP_ACT_KILL_PROCESS);
}


int java_seccomp_rules(struct config *_config) {
    // the JVM looks up the name of the user when it starts, for which libc tries to connect to nscd
    return _node_seccomp_rules(SCMP_ACT_ERRNO(EACCES));
}
