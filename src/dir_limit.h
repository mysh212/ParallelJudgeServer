#ifndef JUDGER_DIR_LIMIT_H
#define JUDGER_DIR_LIMIT_H

#include <time.h>

// The limits besides the size, they also bound the work of one check.
// The directory itself is not counted, only what is in it.
#define DIR_MAX_ENTRIES 1000
#define DIR_MAX_DEPTH 32

enum {
    DIR_WITHIN_LIMIT = 0,
    DIR_LIMIT_EXCEEDED = 1,
    // the deadline passed, or something could not be read
    DIR_UNKNOWN = -1
};

// Check a directory that a hostile program may change at the same time. It never leaves the directory, does not
// follow links and only opens directories. dir_fd stays open and its position is not changed.
// deadline: CLOCK_MONOTONIC, NULL if there is none
int check_dir(int dir_fd, long max_size, const struct timespec *deadline);

#endif //JUDGER_DIR_LIMIT_H
