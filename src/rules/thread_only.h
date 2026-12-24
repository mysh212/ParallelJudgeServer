#ifndef JUDGER_THREAD_ONLY_H
#define JUDGER_THREAD_ONLY_H

#include <stdbool.h>
#include <seccomp.h>

// allow creating threads, but not processes
// default_kill: whether the default action of ctx is kill (whitelist) or allow (blacklist)
int allow_threads_only(scmp_filter_ctx ctx, bool default_kill);

#endif //JUDGER_THREAD_ONLY_H
