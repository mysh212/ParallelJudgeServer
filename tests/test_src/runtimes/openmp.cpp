// what OpenMP programs need besides the system calls of the start: threads, large blocks, random numbers
#include <cstdio>
#include <omp.h>
#include <random>
#include <vector>

int main() {
    long long n, sum = 0;
    if (scanf("%lld", &n) != 1) {
        return 1;
    }
    std::vector<unsigned> seeds(4);
    #pragma omp parallel num_threads(4)
    {
        std::random_device device;
        seeds[omp_get_thread_num()] = device();
        #pragma omp for reduction(+:sum) schedule(dynamic, 100)
        for (long long i = 1; i <= n; i++) {
            sum += i;
        }
    }
    printf("%lld\n", sum);
    return omp_get_max_threads() > 0 ? 0 : 2;
}
