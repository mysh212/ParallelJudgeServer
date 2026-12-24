import os

JUDGER_WORKSPACE_BASE = "/judger/run"
LOG_BASE = "/log"

COMPILER_LOG_PATH = os.path.join(LOG_BASE, "compile.log")
JUDGER_RUN_LOG_PATH = os.path.join(LOG_BASE, "judger.log")
SERVER_LOG_PATH = os.path.join(LOG_BASE, "judge_server.log")

TEST_CASE_DIR = "/test_case"
SPJ_EXE_DIR = "/judger/spj"
CPU_SLOT_DIR = "/judger/slots"

# Users for submissions, test cases and special judges, see uid_pool.py. They do not need to exist in /etc/passwd.
# More than can be in use at the same time, a request that finds none has to wait.
FIRST_RUN_UID = 20000
RUN_UID_COUNT = 10000
UID_POOL_DIR = "/judger/uids"

# the packages of the Go standard library, already compiled
GO_CACHE_DIR = "/judger/go-cache"
