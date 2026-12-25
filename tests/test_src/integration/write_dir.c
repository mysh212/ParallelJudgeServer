// writes to the working directory in different ways
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define NOT_SUPPORTED 100

static char block[256 * 1024];

static int write_file(const char *name, size_t size) {
    int fd = open(name, O_WRONLY | O_CREAT, 0600);
    if (fd < 0 || write(fd, block, size) != (ssize_t) size) {
        return 1;
    }
    close(fd);
    return 0;
}

static int write_files(int count, size_t size) {
    for (int i = 0; i < count; i++) {
        char name[32];
        snprintf(name, sizeof(name), "%d", i);
        if (write_file(name, size) != 0) {
            return 1;
        }
    }
    return 0;
}

int main(int argc, char *argv[]) {
    const char *mode = argv[1];
    if (strcmp(mode, "small") == 0) {
        // links are not followed
        return write_files(4, sizeof(block)) || symlink("/usr", "directory") || symlink("/proc/kcore", "file");
    }
    if (strcmp(mode, "large") == 0) {
        return write_files(16, sizeof(block));
    }
    if (strcmp(mode, "large_and_sleep") == 0) {
        int result = write_files(16, sizeof(block));
        sleep(1000);
        return result;
    }
    if (strcmp(mode, "subdirectory") == 0) {
        return mkdir("a", 0700) || chdir("a") || mkdir("b", 0) || chmod("b", 0700) || chdir("b") ||
               write_files(16, sizeof(block)) || chmod(".", 0);
    }
    if (strcmp(mode, "many_files") == 0) {
        return write_files(1500, 0);
    }
    if (strcmp(mode, "deep") == 0) {
        for (int i = 0; i < 100; i++) {
            if (mkdir("d", 0700) != 0 || chdir("d") != 0) {
                return 1;
            }
        }
        return 0;
    }
    if (strcmp(mode, "beyond_end") == 0) {
        // the size of the file stays 0
        int fd = open("file", O_WRONLY | O_CREAT, 0600);
        if (fd < 0) {
            return 1;
        }
        if (fallocate(fd, FALLOC_FL_KEEP_SIZE, 0, 8 * 1024 * 1024) != 0) {
            return errno == EOPNOTSUPP ? NOT_SUPPORTED : 1;
        }
        return 0;
    }
    return 2;
}
