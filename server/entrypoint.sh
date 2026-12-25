#!/bin/sh
set -ex

rm -rf /judger/*
mkdir -p /judger/run /judger/spj /judger/slots /judger/uids

chmod 711 /judger /judger/run

# only for the server, special judges get a copy
chmod 700 /judger/spj /judger/slots /judger/uids

# it has to be in the same file system as the submissions, see compiler.py
cp -R /app/go-cache /judger/go-cache

# user programs must not leave files behind for other submissions
for dir in /tmp /var/tmp /run/lock /dev/shm /dev/mqueue; do
    if [ -d "$dir" ] && ! chmod 700 "$dir"; then
        # not writable for anyone if the file system is read only
        echo "can not change the mode of $dir"
    fi
done

# A program could hide shared memory from its memory limit by mapping it. No language needs it.
chmod 600 /dev/zero

CPU_CORE_NUM="$(nproc)"
if [ "$CPU_CORE_NUM" -lt 2 ]; then
    export WORKER_NUM=2;
else
    export WORKER_NUM="$CPU_CORE_NUM";
fi

# nobody uses the control socket, and the home directory it would be in is read only
exec .venv/bin/gunicorn server:app --workers $WORKER_NUM --threads 4 --no-control-socket --error-logfile /log/gunicorn.log --bind 0.0.0.0:8080
