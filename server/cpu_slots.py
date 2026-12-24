"""Limits how many CPU cores the running user programs use, across all gunicorn workers.

Every core is a lock file. A program takes one lock per thread it is expected to run, so programs
limited by wall clock time do not get slower because other submissions are judged at the same time.
"""
import fcntl
import os
import time
from contextlib import contextmanager


@contextmanager
def _locked(path):
    with open(path, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


@contextmanager
def cpu_slots(slot_dir, total, wanted):
    wanted = min(max(wanted, 1), total)
    os.makedirs(slot_dir, mode=0o700, exist_ok=True)
    held = []
    indexes = []
    try:
        # Only one program collects slots at a time, otherwise two could wait for each other forever,
        # or a program that needs many slots could be overtaken again and again.
        with _locked(os.path.join(slot_dir, "queue")):
            free = list(range(total))
            while len(held) < wanted:
                for index in list(free):
                    f = open(os.path.join(slot_dir, str(index)), "w")
                    try:
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        f.close()
                        continue
                    held.append(f)
                    indexes.append(index)
                    free.remove(index)
                    if len(held) == wanted:
                        break
                else:
                    time.sleep(0.005)
        yield indexes
    finally:
        for f in held:
            f.close()
