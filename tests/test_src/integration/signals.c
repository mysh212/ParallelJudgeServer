#include <signal.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

int main(int argc, char *argv[]) {
    if (strcmp(argv[1], "usr1") == 0) {
        raise(SIGUSR1);
    }
    else if (strcmp(argv[1], "stop") == 0) {
        raise(SIGSTOP);
    }
    else {
        // stop, but let a timer continue the program again and again
        struct sigevent event;
        memset(&event, 0, sizeof(event));
        event.sigev_notify = SIGEV_SIGNAL;
        event.sigev_signo = SIGCONT;
        struct itimerspec interval = {{0, 20 * 1000 * 1000}, {0, 20 * 1000 * 1000}};
        timer_t timer;
        if (timer_create(CLOCK_MONOTONIC, &event, &timer) != 0 || timer_settime(timer, 0, &interval, NULL) != 0) {
            return 1;
        }
        while (1) {
            raise(SIGSTOP);
        }
    }
    return 0;
}
