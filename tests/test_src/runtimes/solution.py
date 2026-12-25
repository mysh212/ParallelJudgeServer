import random
import sys
import threading

n = int(sys.stdin.readline())
result = []
thread = threading.Thread(target=lambda: result.append(sum(range(n + 1))))
thread.start()
thread.join()
random.SystemRandom().random()
print(result[0])
