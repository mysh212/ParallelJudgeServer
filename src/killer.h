#ifndef JUDGER_KILLER_H
#define JUDGER_KILLER_H

#include <pthread.h>
#include <stdbool.h>
#include <sys/types.h>

struct monitor {
    pid_t pid;
    int max_real_time;
    // UNLIMITED if the memory usage does not have to be checked while the program runs
    long max_memory;
    // a directory the process can write to, -1 if its size is not limited
    int dir_fd;
    long max_dir_size;

    pthread_t thread;
    pthread_mutex_t mutex;
    pthread_cond_t stopped_cond;
    bool stopped;
    // read these after stop_monitor
    bool timed_out;
    bool out_of_memory;
    bool dir_limit_exceeded;
};

int kill_pid(pid_t pid);

// kill and reap all child processes, returns 0 if none is left
int kill_children(void);

// kill all processes of the user, call it only if nothing else runs as this user
int kill_user(uid_t uid);

// kill the process as soon as it exceeds a limit
int start_monitor(struct monitor *monitor);
// has to be called before the process is reaped, so that its pid can not belong to another process
void stop_monitor(struct monitor *monitor);

#endif //JUDGER_KILLER_H
