// does one thing that the seccomp rules treat differently, returns 0 if it worked and errno if not
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ipc.h>
#include <sys/mman.h>
#include <sys/ptrace.h>
#include <sys/random.h>
#include <sys/resource.h>
#include <sys/shm.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <unistd.h>

static void *set_flag(void *arg) {
    *(int *) arg = 1;
    return NULL;
}

static void *trace_me(void *arg) {
    *(int *) arg = ptrace(PTRACE_TRACEME, 0, NULL, NULL) == 0 ? 0 : errno;
    return NULL;
}

int main(int argc, char *argv[]) {
    const char *action = argv[1];
    long result = -1;
    if (strcmp(action, "socket") == 0) {
        result = socket(AF_UNIX, SOCK_STREAM, 0);
    }
    else if (strcmp(action, "prlimit") == 0) {
        struct rlimit limit;
        result = prlimit(atoi(argv[2]), RLIMIT_CPU, NULL, &limit);
    }
    else if (strcmp(action, "create_read_only") == 0) {
        result = open(argv[2], O_RDONLY | O_CREAT, 0600);
    }
    else if (strcmp(action, "read") == 0) {
        result = open(argv[2], O_RDONLY);
    }
    else if (strcmp(action, "write") == 0) {
        result = open(argv[2], O_WRONLY | O_CREAT, 0600);
    }
    else if (strcmp(action, "thread") == 0) {
        pthread_t thread;
        int flag = 0;
        errno = pthread_create(&thread, NULL, set_flag, &flag);
        if (errno == 0) {
            pthread_join(thread, NULL);
            result = flag ? 0 : -1;
        }
    }
    else if (strcmp(action, "shmget") == 0) {
        int id = shmget(IPC_PRIVATE, 4096, IPC_CREAT | 0600);
        result = id;
        if (id >= 0) {
            shmctl(id, IPC_RMID, NULL);
        }
    }
    else if (strcmp(action, "memfd_create") == 0) {
        result = syscall(SYS_memfd_create, "test", 0);
    }
    else if (strcmp(action, "trace_thread") == 0) {
        pthread_t thread;
        int error = 0;
        errno = pthread_create(&thread, NULL, trace_me, &error);
        if (errno == 0) {
            pthread_join(thread, NULL);
            errno = error;
            result = error == 0 ? 0 : -1;
        }
    }
    else if (strcmp(action, "realloc") == 0) {
        // blocks of this size have their own mapping
        char *block = malloc(1024 * 1024);
        if (block != NULL) {
            block[0] = 1;
            block = realloc(block, 32 * 1024 * 1024);
            result = block != NULL && block[0] == 1 ? 0 : -1;
        }
    }
    else if (strcmp(action, "getrandom") == 0) {
        char buffer[16];
        result = getrandom(buffer, sizeof(buffer), 0);
    }
    else if (strcmp(action, "shared_memory") == 0) {
        result = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0) == MAP_FAILED ? -1 : 0;
    }
    else if (strcmp(action, "abort") == 0) {
        abort();
    }
    return result >= 0 ? 0 : errno;
}
