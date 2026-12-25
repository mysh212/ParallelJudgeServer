// leaves a process behind that is not its child any more and runs in its own session, and prints the pid of it
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int argc, char *argv[]) {
    int fds[2];
    if (pipe(fds) != 0) {
        return 1;
    }
    pid_t pid = fork();
    if (pid < 0) {
        return 2;
    }
    if (pid == 0) {
        setsid();
        if (fork() != 0) {
            _exit(0);
        }
        pid_t own_pid = getpid();
        if (write(fds[1], &own_pid, sizeof(own_pid)) != sizeof(own_pid)) {
            _exit(1);
        }
        if (strcmp(argv[1], "run_away") == 0) {
            // always has a new pid
            while (1) {
                if (fork() > 0) {
                    _exit(0);
                }
            }
        }
        while (1) {
            sleep(1000);
        }
    }
    pid_t leftover;
    if (read(fds[0], &leftover, sizeof(leftover)) != sizeof(leftover)) {
        return 3;
    }
    waitpid(pid, NULL, 0);
    printf("%d", (int) leftover);
    return 0;
}
