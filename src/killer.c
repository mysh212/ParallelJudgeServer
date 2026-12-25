#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <sys/wait.h>
#include <pthread.h>
#include <unistd.h>
#include <signal.h>

#include "killer.h"
#include "runner.h"
#include "dir_limit.h"

// in ms
#define MEMORY_CHECK_INTERVAL 10
#define DIR_CHECK_INTERVAL 50
#define MAX_WAIT 60000


int kill_pid(pid_t pid) {
    return kill(pid, SIGKILL);
}


static pid_t get_parent_pid(const char *pid) {
    char path[64], content[512];
    snprintf(path, sizeof(path), "/proc/%.20s/stat", pid);
    FILE *fp = fopen(path, "r");
    if (fp == NULL) {
        return -1;
    }
    size_t length = fread(content, 1, sizeof(content) - 1, fp);
    fclose(fp);
    content[length] = '\0';

    // pid (comm) state ppid ..., comm is chosen by the user program and may contain anything
    char *comm_end = strrchr(content, ')');
    int parent_pid;
    if (comm_end == NULL || sscanf(comm_end + 1, " %*c %d", &parent_pid) != 1) {
        return -1;
    }
    return parent_pid;
}


int kill_children(void) {
    const struct timespec interval = {0, 1000 * 1000};
    // killing a process hands its children over to us, so repeat until nothing is left, for up to about 5s
    for (int i = 0; i < 5000; i++) {
        pid_t pid;
        while ((pid = waitpid(-1, NULL, WNOHANG)) > 0);
        if (pid < 0) {
            // no more children
            return 0;
        }

        DIR *proc = opendir("/proc");
        if (proc == NULL) {
            return -1;
        }
        struct dirent *entry;
        while ((entry = readdir(proc)) != NULL) {
            if (isdigit((unsigned char) entry->d_name[0]) && get_parent_pid(entry->d_name) == getpid()) {
                kill_pid(atoi(entry->d_name));
            }
        }
        closedir(proc);
        nanosleep(&interval, NULL);
    }
    return -1;
}


int kill_user(uid_t uid) {
    // The processes may run faster than we can find them in /proc. The kernel kills all of them at once,
    // but only for a process running as the same user.
    // They could kill this process first, then try again.
    for (int i = 0; i < 100; i++) {
        pid_t pid = fork();
        if (pid < 0) {
            return -1;
        }
        if (pid == 0) {
            if (setuid(uid) != 0) {
                _exit(1);
            }
            _exit(kill(-1, SIGKILL) == 0 || errno == ESRCH ? 0 : 1);
        }
        // they could also stop this process, which must not make us wait forever
        int status;
        if (waitpid(pid, &status, WUNTRACED) != pid) {
            return -1;
        }
        if (WIFSTOPPED(status)) {
            kill_pid(pid);
            if (waitpid(pid, &status, 0) != pid) {
                return -1;
            }
        }
        if (WIFEXITED(status)) {
            return WEXITSTATUS(status) == 0 ? 0 : -1;
        }
    }
    return -1;
}


// resident memory in bytes, 0 if unknown
static long read_statm(const char *path) {
    char content[128];
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return 0;
    }
    ssize_t length = read(fd, content, sizeof(content) - 1);
    close(fd);
    if (length <= 0) {
        return 0;
    }
    content[length] = '\0';
    long pages;
    return sscanf(content, "%*s %ld", &pages) == 1 ? pages * sysconf(_SC_PAGESIZE) : 0;
}


static long get_memory(pid_t pid) {
    char path[64];
    snprintf(path, sizeof(path), "/proc/%d/statm", (int) pid);
    long memory = read_statm(path);
    if (memory > 0) {
        return memory;
    }

    // the main thread has no memory any more after it called pthread_exit, but the other threads still share it
    snprintf(path, sizeof(path), "/proc/%d/task", (int) pid);
    DIR *tasks = opendir(path);
    if (tasks == NULL) {
        return 0;
    }
    struct dirent *entry;
    while (memory == 0 && (entry = readdir(tasks)) != NULL) {
        if (isdigit((unsigned char) entry->d_name[0])) {
            snprintf(path, sizeof(path), "/proc/%d/task/%.20s/statm", (int) pid, entry->d_name);
            memory = read_statm(path);
        }
    }
    closedir(tasks);
    return memory;
}


static void add_ms(struct timespec *time, int ms) {
    time->tv_sec += ms / 1000;
    time->tv_nsec += (long) (ms % 1000) * 1000 * 1000;
    if (time->tv_nsec >= 1000 * 1000 * 1000) {
        time->tv_sec++;
        time->tv_nsec -= 1000 * 1000 * 1000;
    }
}


static bool is_before(const struct timespec *a, const struct timespec *b) {
    return a->tv_sec < b->tv_sec || (a->tv_sec == b->tv_sec && a->tv_nsec < b->tv_nsec);
}


static void set_earlier(struct timespec *time, const struct timespec *other) {
    if (is_before(other, time)) {
        *time = *other;
    }
}


static void *monitor_thread(void *arg) {
    struct monitor *monitor = arg;
    struct timespec now, deadline, next_dir_check;
    clock_gettime(CLOCK_MONOTONIC, &now);
    deadline = now;
    if (monitor->max_real_time != UNLIMITED) {
        // a bit later, so that the measured time is really above the limit
        add_ms(&deadline, monitor->max_real_time);
        add_ms(&deadline, 50);
    }
    next_dir_check = now;
    add_ms(&next_dir_check, DIR_CHECK_INTERVAL);

    pthread_mutex_lock(&monitor->mutex);
    while (!monitor->stopped) {
        clock_gettime(CLOCK_MONOTONIC, &now);
        if (monitor->max_real_time != UNLIMITED && !is_before(&now, &deadline)) {
            monitor->timed_out = true;
        }
        if (monitor->max_memory != UNLIMITED && get_memory(monitor->pid) > monitor->max_memory) {
            monitor->out_of_memory = true;
        }
        if (monitor->dir_fd >= 0 && !monitor->timed_out && !is_before(&now, &next_dir_check)) {
            // stops at the deadline, the time limit is checked again below in that case
            if (check_dir(monitor->dir_fd, monitor->max_dir_size,
                          monitor->max_real_time != UNLIMITED ? &deadline : NULL) == DIR_LIMIT_EXCEEDED) {
                monitor->dir_limit_exceeded = true;
            }
            // it may have taken a while, always leave time for other work between two checks
            clock_gettime(CLOCK_MONOTONIC, &now);
            next_dir_check = now;
            add_ms(&next_dir_check, DIR_CHECK_INTERVAL);
        }
        if (monitor->timed_out || monitor->out_of_memory || monitor->dir_limit_exceeded) {
            kill_pid(monitor->pid);
            break;
        }

        // a time in the past only means that the next check follows immediately
        struct timespec wake_up = now;
        add_ms(&wake_up, monitor->max_memory != UNLIMITED ? MEMORY_CHECK_INTERVAL : MAX_WAIT);
        if (monitor->max_real_time != UNLIMITED) {
            set_earlier(&wake_up, &deadline);
        }
        if (monitor->dir_fd >= 0) {
            set_earlier(&wake_up, &next_dir_check);
        }
        pthread_cond_timedwait(&monitor->stopped_cond, &monitor->mutex, &wake_up);
    }
    pthread_mutex_unlock(&monitor->mutex);
    return NULL;
}


int start_monitor(struct monitor *monitor) {
    pthread_condattr_t attr;
    monitor->stopped = monitor->timed_out = monitor->out_of_memory = monitor->dir_limit_exceeded = false;
    if (pthread_mutex_init(&monitor->mutex, NULL) != 0 || pthread_condattr_init(&attr) != 0 ||
        pthread_condattr_setclock(&attr, CLOCK_MONOTONIC) != 0 ||
        pthread_cond_init(&monitor->stopped_cond, &attr) != 0) {
        return -1;
    }
    return pthread_create(&monitor->thread, NULL, monitor_thread, monitor) == 0 ? 0 : -1;
}


void stop_monitor(struct monitor *monitor) {
    pthread_mutex_lock(&monitor->mutex);
    monitor->stopped = true;
    pthread_cond_signal(&monitor->stopped_cond);
    pthread_mutex_unlock(&monitor->mutex);
    pthread_join(monitor->thread, NULL);
}
