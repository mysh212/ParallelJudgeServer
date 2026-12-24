#define _GNU_SOURCE
#define _POSIX_SOURCE

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sched.h>
#include <signal.h>
#include <pthread.h>
#include <stdbool.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>

#include <sys/prctl.h>
#include <sys/wait.h>
#include <sys/resource.h>
#include <sys/types.h>

#include "runner.h"
#include "killer.h"
#include "child.h"
#include "logger.h"
#include "dir_limit.h"

void init_result(struct result *_result) {
    _result->result = _result->error = SUCCESS;
    _result->cpu_time = _result->real_time = _result->signal = _result->exit_code = 0;
    _result->memory = 0;
}


// Kill everything that is left of the user program. It may have left processes behind, or may only be stopped.
static int kill_all(struct config *_config) {
    int user_result = _config->exclusive_uid ? kill_user(_config->uid) : 0;
    return kill_children() == 0 && user_result == 0 ? 0 : -1;
}


void run(struct config *_config, struct result *_result) {
    // init log fp
    FILE *log_fp = log_open(_config->log_path);

    // init result
    init_result(_result);

    // check whether current user is root
    uid_t uid = getuid();
    if (uid != 0) {
        ERROR_EXIT(ROOT_REQUIRED);
    }

    // check args
    if ((_config->max_cpu_time < 1 && _config->max_cpu_time != UNLIMITED) ||
        (_config->max_real_time < 1 && _config->max_real_time != UNLIMITED) ||
        (_config->max_stack < 1) ||
        (_config->max_memory < 1 && _config->max_memory != UNLIMITED) ||
        (_config->max_process_number < 1 && _config->max_process_number != UNLIMITED) ||
        (_config->max_output_size < 1 && _config->max_output_size != UNLIMITED) ||
        (_config->max_dir_size < 1 && _config->max_dir_size != UNLIMITED) ||
        // this would kill every process there is
        (_config->exclusive_uid && _config->uid == 0)) {
        ERROR_EXIT(INVALID_CONFIG);
    }

    // The user program can write into this directory, but it can not replace the directory itself.
    // Keep it open, so that every check looks at the same one.
    int dir_fd = -1;
    if (_config->writable_dir != NULL && _config->max_dir_size != UNLIMITED) {
        dir_fd = open(_config->writable_dir, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        if (dir_fd < 0) {
            ERROR_EXIT(INVALID_CONFIG);
        }
    }

    // record current time, with the same clock as the monitor
    struct timespec start, end;
    clock_gettime(CLOCK_MONOTONIC, &start);

    // processes orphaned by the user program become our children, so that they can be killed below
    if (prctl(PR_SET_CHILD_SUBREAPER, 1) != 0) {
        ERROR_EXIT(FORK_FAILED);
    }

    // the user program can send itself any signal, so a signal can not tell a failure of the judger
    int failure_pipe[2];
    if (pipe2(failure_pipe, O_CLOEXEC | O_NONBLOCK) != 0) {
        ERROR_EXIT(FORK_FAILED);
    }
    _config->failure_fd = failure_pipe[1];

    pid_t child_pid = fork();

    // pid < 0 shows clone failed
    if (child_pid < 0) {
        ERROR_EXIT(FORK_FAILED);
    }
    else if (child_pid == 0) {
        child_process(log_fp, _config);
    }
    else if (child_pid > 0){
        // languages that can not run with RLIMIT_AS are killed when they really use too much memory
        struct monitor monitor;
        memset(&monitor, 0, sizeof(monitor));
        bool use_monitor = false;
        monitor.pid = child_pid;
        monitor.max_real_time = _config->max_real_time;
        monitor.max_memory = _config->memory_limit_check_only ? _config->max_memory : UNLIMITED;
        monitor.dir_fd = dir_fd;
        monitor.max_dir_size = _config->max_dir_size;
        if (monitor.max_real_time != UNLIMITED || monitor.max_memory != UNLIMITED || dir_fd >= 0) {
            if (start_monitor(&monitor) != 0) {
                kill_pid(child_pid);
                kill_all(_config);
                ERROR_EXIT(PTHREAD_FAILED);
            }
            use_monitor = true;
        }

        int status;
        struct rusage resource_usage;

        // wait until the child stops running, but do not reap it while the monitor may still kill it
        siginfo_t info;
        info.si_code = 0;
        while (waitid(P_PID, (id_t) child_pid, &info, WEXITED | WSTOPPED | WNOWAIT) != 0 && errno == EINTR);
        // get end time
        clock_gettime(CLOCK_MONOTONIC, &end);
        // A timer can continue a stopped program. From here on nothing checks its limits any more, so it must not
        // run again. Its pid can not belong to another process, because it is not reaped yet.
        if (info.si_code != CLD_EXITED && info.si_code != CLD_KILLED && info.si_code != CLD_DUMPED) {
            kill_pid(child_pid);
        }
        if (use_monitor) {
            stop_monitor(&monitor);
        }

        // wait for child process to terminate
        // on success, returns the process ID of the child whose state has changed;
        // On error, -1 is returned.
        if (wait4(child_pid, &status, 0, &resource_usage) == -1) {
            kill_pid(child_pid);
            kill_all(_config);
            ERROR_EXIT(WAIT_FAILED);
        }
        _result->real_time = (int) ((end.tv_sec - start.tv_sec) * 1000 + (end.tv_nsec - start.tv_nsec) / 1000000);

        bool all_killed = kill_all(_config) == 0;
        if (!all_killed) {
            LOG_WARNING(log_fp, "some processes of the user program may still be running");
        }

        // nothing writes to the directory any more, so this sees what is really left
        bool dir_limit_exceeded = false;
        if (dir_fd >= 0) {
            int dir_state = check_dir(dir_fd, _config->max_dir_size, NULL);
            if (dir_state == DIR_UNKNOWN) {
                LOG_WARNING(log_fp, "can not check the size of the writable directory");
            }
            dir_limit_exceeded = monitor.dir_limit_exceeded || dir_state == DIR_LIMIT_EXCEEDED;
            close(dir_fd);
        }

        if (WIFSIGNALED(status) != 0) {
            _result->signal = WTERMSIG(status);
        }

        char failure;
        if (read(failure_pipe[0], &failure, 1) == 1) {
            _result->result = SYSTEM_ERROR;
        }
        else {
            _result->exit_code = WEXITSTATUS(status);
            _result->cpu_time = (int) ((resource_usage.ru_utime.tv_sec + resource_usage.ru_stime.tv_sec) * 1000 +
                                       (resource_usage.ru_utime.tv_usec + resource_usage.ru_stime.tv_usec) / 1000);
            _result->memory = resource_usage.ru_maxrss * 1024;

            if (_result->exit_code != 0) {
                _result->result = RUNTIME_ERROR;
            }

            if (_result->signal == SIGSEGV) {
                if (_config->max_memory != UNLIMITED && _result->memory > _config->max_memory) {
                    _result->result = MEMORY_LIMIT_EXCEEDED;
                }
                else {
                    _result->result = RUNTIME_ERROR;
                }
            }
            else {
                if (_result->signal != 0) {
                    _result->result = RUNTIME_ERROR;
                }
                if ((_config->max_memory != UNLIMITED && _result->memory > _config->max_memory) ||
                    (use_monitor && monitor.out_of_memory)) {
                    _result->result = MEMORY_LIMIT_EXCEEDED;
                }
                if (_config->max_real_time != UNLIMITED && (_result->real_time > _config->max_real_time || monitor.timed_out)) {
                    _result->result = REAL_TIME_LIMIT_EXCEEDED;
                }
                if (_config->max_cpu_time != UNLIMITED && _result->cpu_time > _config->max_cpu_time) {
                    _result->result = CPU_TIME_LIMIT_EXCEEDED;
                }
            }

            // looks the same as a single file above max_output_size
            if (dir_limit_exceeded) {
                _result->result = RUNTIME_ERROR;
                _result->signal = SIGXFSZ;
                _result->exit_code = 0;
            }
        }

        // what is left can change the files of this run, and those of the next one with the same uid
        if (_config->exclusive_uid && !all_killed) {
            _result->result = SYSTEM_ERROR;
            _result->error = WAIT_FAILED;
        }

        close(failure_pipe[0]);
        close(failure_pipe[1]);
        log_close(log_fp);
    }
}
