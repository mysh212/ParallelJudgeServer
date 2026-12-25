#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "dir_limit.h"


struct scan {
    long remaining_size;
    int entries;
    const struct timespec *deadline;
    bool incomplete;
    // files that were already counted. They are found twice if they have two names, or if they are renamed meanwhile.
    int files;
    dev_t devices[DIR_MAX_ENTRIES];
    ino_t inodes[DIR_MAX_ENTRIES];
};


static bool is_over(const struct timespec *deadline) {
    struct timespec now;
    if (deadline == NULL) {
        return false;
    }
    clock_gettime(CLOCK_MONOTONIC, &now);
    return now.tv_sec > deadline->tv_sec || (now.tv_sec == deadline->tv_sec && now.tv_nsec >= deadline->tv_nsec);
}


// the program may have deleted or replaced it since it was listed, that is not a failure
static bool has_changed(int error) {
    return error == ENOENT || error == ENOTDIR || error == ELOOP;
}


static bool is_new_file(struct scan *scan, const struct stat *file) {
    for (int i = 0; i < scan->files; i++) {
        if (scan->inodes[i] == file->st_ino && scan->devices[i] == file->st_dev) {
            return false;
        }
    }
    // there are never more files than entries
    scan->devices[scan->files] = file->st_dev;
    scan->inodes[scan->files] = file->st_ino;
    scan->files++;
    return true;
}


// false if the size is above the limit
static bool add_size(struct scan *scan, const struct stat *file) {
    // Space can be allocated beyond the end of a file, and a sparse file needs all of its size when it is copied.
    // The size may be anything up to the maximum of off_t, so do not multiply or add before comparing.
    if (file->st_size > scan->remaining_size || file->st_blocks > scan->remaining_size / 512) {
        return false;
    }
    long allocated = (long) file->st_blocks * 512;
    scan->remaining_size -= file->st_size > allocated ? (long) file->st_size : allocated;
    return true;
}


// false if a limit is exceeded
static bool scan_dir(struct scan *scan, int parent_fd, const char *name, int depth) {
    int fd = openat(parent_fd, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) {
        scan->incomplete = scan->incomplete || !has_changed(errno);
        return true;
    }
    // a DIR must not be used by two threads, but every check opens its own
    DIR *dir = fdopendir(fd);
    if (dir == NULL) {
        close(fd);
        scan->incomplete = true;
        return true;
    }

    bool within_limit = true;
    while (within_limit) {
        if (is_over(scan->deadline)) {
            scan->incomplete = true;
            break;
        }
        errno = 0;
        struct dirent *entry = readdir(dir);
        if (entry == NULL) {
            scan->incomplete = scan->incomplete || (errno != 0 && !has_changed(errno));
            break;
        }
        if (strcmp(entry->d_name, ".") == 0 || strcmp(entry->d_name, "..") == 0) {
            continue;
        }
        if (++scan->entries > DIR_MAX_ENTRIES) {
            within_limit = false;
            break;
        }

        struct stat file;
        if (fstatat(fd, entry->d_name, &file, AT_SYMLINK_NOFOLLOW) != 0) {
            scan->incomplete = scan->incomplete || !has_changed(errno);
            continue;
        }
        if (is_new_file(scan, &file)) {
            within_limit = add_size(scan, &file);
        }
        if (within_limit && S_ISDIR(file.st_mode)) {
            within_limit = depth < DIR_MAX_DEPTH && scan_dir(scan, fd, entry->d_name, depth + 1);
        }
    }
    closedir(dir);
    return within_limit;
}


int check_dir(int dir_fd, long max_size, const struct timespec *deadline) {
    struct scan scan;
    memset(&scan, 0, sizeof(scan));
    scan.remaining_size = max_size;
    scan.deadline = deadline;
    if (!scan_dir(&scan, dir_fd, ".", 1)) {
        return DIR_LIMIT_EXCEEDED;
    }
    return scan.incomplete ? DIR_UNKNOWN : DIR_WITHIN_LIMIT;
}
