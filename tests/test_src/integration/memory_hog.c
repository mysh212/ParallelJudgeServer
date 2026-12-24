// uses more and more memory without ever stopping
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void *use_memory(void *arg) {
    while (1) {
        size_t size = 1024 * 1024;
        char *block = malloc(size);
        if (block != NULL) {
            memset(block, 1, size);
        }
        usleep(2000);
    }
    return NULL;
}

int main(int argc, char *argv[]) {
    if (argc > 1) {
        // only the main thread ends, /proc/<pid>/statm is empty from then on
        pthread_t thread;
        if (pthread_create(&thread, NULL, use_memory, NULL) != 0) {
            return 1;
        }
        pthread_exit(NULL);
    }
    use_memory(NULL);
    return 0;
}
