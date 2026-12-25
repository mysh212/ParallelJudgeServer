#ifndef JUDGER_SHARED_RESOURCES_H
#define JUDGER_SHARED_RESOURCES_H

#include <seccomp.h>

// These are for rules that allow everything by default

// deny IPC objects that outlive the program, io_uring, memfd_create and ptrace
int deny_shared_resources(scmp_filter_ctx ctx);

// for languages that run without RLIMIT_AS and can call mmap
int deny_shared_anonymous_memory(scmp_filter_ctx ctx);

// deny what the checks of open and openat do not cover
int deny_other_ways_to_write(scmp_filter_ctx ctx);

#endif //JUDGER_SHARED_RESOURCES_H
