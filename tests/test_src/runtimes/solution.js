const n = BigInt(require('fs').readFileSync('/dev/stdin', 'utf8').trim());
// uses the thread pool
require('crypto').pbkdf2('a', 'b', 1000, 16, 'sha256', (error) => {
    if (error) {
        throw error;
    }
    console.log(String(n * (n + 1n) / 2n));
});
