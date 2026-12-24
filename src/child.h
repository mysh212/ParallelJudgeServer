#ifndef JUDGER_CHILD_H
#define JUDGER_CHILD_H

#include <errno.h>
#include <stdbool.h>
#include <string.h>
#include <unistd.h>
#include "runner.h"

#define CHILD_ERROR_EXIT(error_code)\
    {\
        /* report first, the seccomp rules may already be loaded and kill us for what logging does */ \
        int child_errno = errno; \
        bool reported = write(_config->failure_fd, "", 1) == 1; \
        LOG_FATAL(log_fp, "Error: System errno: %s; Internal errno: "#error_code, strerror(child_errno)); \
        close_file(input_file); \
        if (output_file == error_file) { \
            close_file(output_file); \
        } else { \
            close_file(output_file); \
            close_file(error_file);  \
        } \
        if (!reported) { \
            LOG_FATAL(log_fp, "Error: can not report the failure"); \
        } \
        raise(SIGUSR1);  \
        exit(EXIT_FAILURE); \
    }


void child_process(FILE *log_fp, struct config *_config);

#endif //JUDGER_CHILD_H
