# JudgeServer

[Document](http://opensource.qduoj.com/)


## Checkers

`/judge` accepts an optional `checker` that decides how the output is compared with the answer.
It is ignored for special judge problems.

| checker | comparison |
| --- | --- |
| `default` | line by line, ignoring blank lines and trailing whitespace |
| `strict` | exact, only whitespace at the end of the file is ignored |
| `wcmp` / `casewcmp` | sequence of tokens / same, case insensitive |
| `lcmp` | line by line, each line as a sequence of tokens |
| `fcmp` | line by line, exact |
| `ncmp` / `uncmp` | sequence of 64-bit integers, ordered / unordered |
| `rcmp4` / `rcmp6` / `rcmp9` | sequence of doubles, absolute or relative error 1e-4 / 1e-6 / 1e-9 |
| `nyesno` | sequence of YES / NO, case insensitive |

Trailing blank lines are ignored by every checker.

## Special judge

The `command` of `spj_config` may use `{in_file_path}`, `{user_out_file_path}` and `{ans_file_path}`.
The answer is `/dev/null` if the test case has none. Exit code 0 means accepted, 1 and 2 mean wrong answer,
anything else is a system error.

These are the arguments and exit codes of [testlib](https://github.com/MikeMirzayanov/testlib) checkers, and
`testlib.h` is installed in the image, so they work without changes:

```python
{"exe_name": "spj-{spj_version}", "seccomp_rule": "c_cpp",
 "command": "{exe_path} {in_file_path} {user_out_file_path} {ans_file_path}"}
```

The backend passes the answer only to special judges whose source includes `testlib.h`. All others are called with the
input and the output only, because old templates check that `argc` is 3.

Every run of a special judge has its own user and gets private copies of the input and the answer, and the one output
it judges. It can not read other test cases and can not write any files. Only root has to be able to read the test cases.

## Standard IO

The input is a copy that only the program of this test case can read, so it may also open `/dev/stdin`, as many Node.js
programs do. Opening `/dev/stdout` or `/dev/stderr` does not work, use the already open file descriptors.

## File IO

The program runs in a private directory with a copy of the input. A single file may be as large as the output limit
(twice the answer, at least 16 MB). All files together may take 64 MB plus the size of the input more than that,
otherwise the result is a runtime error.

## Go

The image contains the compiled standard library, `entrypoint.sh` copies it to `/judger/go-cache`, and every compilation
gets a private cache with links to it. `GOCACHE`, `GOPATH` and similar variables of the language configuration are
ignored. Give the compiler 10 s of CPU time and 20 s of real time. Flags that change how the standard library is
compiled, e.g. `-race`, make the cache useless.

## Running it safely

`docker-compose.example.yml` is a starting point. Whatever you change, keep these properties:

* `TOKEN` is random and secret, the same as `JUDGE_SERVER_TOKEN` of the backend. Whoever knows it can run any program
  in the container. The known example values are refused.
* The port is not reachable from outside. The backend uses the docker network.
* The container can reach nothing but the backend, in particular not its Redis and PostgreSQL. Protect Redis with
  `REDIS_PASSWORD` in the backend.
* `mem_limit` and `pids_limit` are set, and `/tmp` and `/judger` have a size limit.

One program runs per core at the same time. If the limits of the container are too small for that, the kernel kills
programs that did nothing wrong. Set these variables in `.env`:

* `JUDGE_MEMORY` (default `4g`): at least cores x the largest memory limit of a problem + 2 GB for `/judger`. A special
  judge counts as a program and may use 3 times the memory limit.
* `JUDGE_PIDS` (default `4096`, enough for 8 cores): at least 300 x cores + 20 x cores x cores. A program may have
  256 + 4 x cores threads.

`/judger` holds the programs, copies of the files of each running test case and the outputs. Make it (and
`JUDGE_MEMORY`) larger if there are many cores and very large test cases.

Every submission, every test case and every special judge, and the compiler of a special judge, has its own user with
a uid from 20000 to 29999. These uids must be usable in the container and must not be used for anything else.

The container needs the capabilities `CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `KILL`, `SETGID` and `SETUID`. `/judger` has to
be a single file system that allows running programs and hard links.

### Upgrading

1. Update the judge server first. An older one does not know the `checker` parameter and the `java` seccomp rule.
2. The new backend needs PostgreSQL 14 or later. OnlineJudgeDeploy uses version 10, its data has to be moved with a dump
   and restore first, see the README of the backend branch.
3. Then update the backend, and run `reset_language.sh` of this repository. The languages are stored in the database,
   so without this Java still runs without a sandbox. The script overwrites languages you changed yourself.

Tests that do not need a running server:

```bash
python3 -m unittest tests/test_checker.py tests/test_judge_client.py
```

Integration tests, and the example of the Python client, need a running server on port 12358 and its token:

```bash
TOKEN=... python3 tests/tests.py
TOKEN=... python3 -m client.Python.client
```
