// asks how much input is left, and uses random_device
#include <iostream>
#include <random>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::random_device device;
    volatile unsigned seed = device();
    (void) seed;
    if (std::cin.rdbuf()->in_avail() <= 0) {
        return 1;
    }
    long long n;
    std::cin >> n;
    std::cout << n * (n + 1) / 2 << "\n";
    return 0;
}
