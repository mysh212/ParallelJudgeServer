"""Hands out users that nobody else is using at the moment, across all gunicorn workers.

Every submission and every test case runs as its own user, so programs can neither read the files of
each other nor send signals to each other, and all processes of a user can be killed at the end.

The lock file is not empty while the user is in use. If the holder dies, the lock is gone but its processes
may still run, so such a user is not used again until the server is restarted (entrypoint.sh deletes the files).
"""
import fcntl
import os
import time
from contextlib import contextmanager


@contextmanager
def lease_uid(lock_dir, first_uid, count):
    os.makedirs(lock_dir, mode=0o700, exist_ok=True)
    while True:
        for index in range(count):
            f = open(os.path.join(lock_dir, str(index)), "a")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                f.close()
                continue
            with f:
                if os.fstat(f.fileno()).st_size:
                    continue
                os.write(f.fileno(), b"in use")
                try:
                    yield first_uid + index
                except Exception:
                    os.ftruncate(f.fileno(), 0)
                    raise
                # not reached if the server is being stopped, then the processes may still run
                os.ftruncate(f.fileno(), 0)
            return
        time.sleep(0.01)
