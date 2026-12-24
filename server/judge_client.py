import _judger
import hashlib
import json
import os
import shutil
import stat
from contextlib import contextmanager
from multiprocessing import Pool
import shlex

import psutil

from checker import BadAnswerError, DEFAULT_CHECKER, check
from config import (CPU_SLOT_DIR, FIRST_RUN_UID, JUDGER_RUN_LOG_PATH, RUN_UID_COUNT, SPJ_EXE_DIR, UID_POOL_DIR)
from cpu_slots import cpu_slots
from exception import JudgeClientError
from uid_pool import lease_uid
from utils import ProblemIOMode

SPJ_WA = 1
# testlib checkers use this for output in a wrong format
SPJ_PE = 2
SPJ_AC = 0
SPJ_ERROR = -1

MIN_OUTPUT_LIMIT = 16 * 1024 * 1024
# programs of File IO problems may also write temporary files
EXTRA_DIR_SIZE = 64 * 1024 * 1024

OMP_THREADS_ENV = "OMP_NUM_THREADS="


def _max_process_number():
    # every test case and special judge runs as its own user, so this only has to be enough for the threads of one JVM
    return 256 + psutil.cpu_count() * 4


def _run(instance, test_case_file_id):
    return instance._judge_one(test_case_file_id)


class JudgeClient(object):
    def __init__(self, run_config, exe_path, max_cpu_time, max_memory, test_case_dir,
                 submission_dir, submission_gid, spj_version, spj_config, io_mode, output=False,
                 checker=DEFAULT_CHECKER):
        self._run_config = run_config
        self._exe_path = exe_path
        self._max_cpu_time = max_cpu_time
        self._max_memory = max_memory
        self._max_real_time = self._max_cpu_time * 3
        self._test_case_dir = test_case_dir
        self._submission_dir = submission_dir
        # may read the program
        self._submission_gid = submission_gid

        self._test_case_info = self._load_test_case_info()

        self._spj_version = spj_version
        self._spj_config = spj_config
        self._output = output
        self._io_mode = io_mode
        self._checker = checker
        self._env = self._run_config.get("env") or []
        # the limits of the special judge do not depend on the language of the submission
        self._spj_max_cpu_time = self._max_cpu_time * 3
        self._spj_max_real_time = self._max_cpu_time * 9
        self._threads = self._get_omp_threads()
        if self._threads:
            # OpenMP threads accumulate CPU time; use wall clock as the limit.
            self._max_real_time = self._max_cpu_time
            self._max_cpu_time = max(self._max_cpu_time * psutil.cpu_count(), self._max_real_time)

        if self._spj_version and self._spj_config:
            self._spj_exe = os.path.join(SPJ_EXE_DIR,
                                         self._spj_config["exe_name"].format(spj_version=self._spj_version))
            if not os.path.exists(self._spj_exe):
                raise JudgeClientError("spj exe not found")

    def _get_omp_threads(self):
        """Number of threads of an OpenMP program, None for other languages"""
        for item in self._env:
            if str(item).startswith(OMP_THREADS_ENV):
                # may be a list, one number for each nesting level
                threads = str(item)[len(OMP_THREADS_ENV):].split(",")[0].strip()
                return int(threads) if threads.isdigit() and int(threads) > 0 else psutil.cpu_count()
        return None

    def _load_test_case_info(self):
        try:
            with open(os.path.join(self._test_case_dir, "info")) as f:
                return json.load(f)
        except IOError:
            raise JudgeClientError("Test case not found")
        except ValueError:
            raise JudgeClientError("Bad test case config")

    def _get_test_case_file_info(self, test_case_file_id):
        return self._test_case_info["test_cases"][test_case_file_id]

    def _compare_output(self, test_case_file_id, user_output_file):
        with open(user_output_file, "rb") as f:
            content = f.read()
        output_md5 = hashlib.md5(content.rstrip()).hexdigest()
        test_case_info = self._get_test_case_file_info(test_case_file_id)
        # identical output is accepted by every checker, no need to read the answer
        if output_md5 == test_case_info["stripped_output_md5"]:
            return output_md5, True
        if self._checker == "strict":
            return output_md5, False
        with open(os.path.join(self._test_case_dir, test_case_info["output_name"]), "rb") as f:
            answer = f.read()
        return output_md5, check(self._checker, answer, content)

    @staticmethod
    def _collect_file_output(user_file, collected_file, uid):
        """
        Copy the output of a File IO problem out of the directory the user program can write to.
        That program controls the path, so never follow a link or open anything but its own regular file.
        """
        try:
            fd = os.open(user_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return
        with os.fdopen(fd, "rb") as src:
            file_stat = os.fstat(fd)
            if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_uid != uid:
                return
            with open(os.open(collected_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as dst:
                shutil.copyfileobj(src, dst)

    def _spj(self, in_file_path, user_out_file_path, ans_file_path):
        """
        Every special judge runs as its own user and gets copies of the files it may read,
        so it can not read the test cases of other problems or the output of other submissions.
        """
        spj_dir = user_out_file_path + ".spj"
        # like a program, so that there are never more copies and processes than cores
        with lease_uid(UID_POOL_DIR, FIRST_RUN_UID, RUN_UID_COUNT) as uid, \
                cpu_slots(CPU_SLOT_DIR, psutil.cpu_count(), 1):
            os.mkdir(spj_dir, 0o700)
            try:
                exe_path = self._copy_for(uid, self._spj_exe, os.path.join(spj_dir, os.path.basename(self._spj_exe)),
                                          0o550)
                in_copy = self._copy_for(uid, in_file_path, os.path.join(spj_dir, "input"), 0o440)
                ans_copy = os.devnull
                if ans_file_path:
                    ans_copy = self._copy_for(uid, ans_file_path, os.path.join(spj_dir, "answer"), 0o440)
                os.chown(spj_dir, 0, uid)
                os.chmod(spj_dir, 0o750)
                os.chown(user_out_file_path, 0, uid)
                os.chmod(user_out_file_path, 0o440)
                return self._run_spj(uid, spj_dir, exe_path, in_copy, user_out_file_path, ans_copy)
            finally:
                # the next program with this uid must not read it
                os.chown(user_out_file_path, 0, 0)
                shutil.rmtree(spj_dir)

    @staticmethod
    def _copy_for(uid, source, target, mode):
        """The copy belongs to root, only the group of the user may read it"""
        with open(source, "rb") as src, \
                open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as dst:
            shutil.copyfileobj(src, dst)
        os.chown(target, 0, uid)
        os.chmod(target, mode)
        return target

    def _run_spj(self, uid, spj_dir, exe_path, in_file_path, user_out_file_path, ans_file_path):
        command = self._spj_config["command"].format(exe_path=exe_path,
                                                     in_file_path=in_file_path,
                                                     user_out_file_path=user_out_file_path,
                                                     ans_file_path=ans_file_path)
        command = shlex.split(command)
        seccomp_rule_name = self._spj_config["seccomp_rule"]
        result = _judger.run(max_cpu_time=self._spj_max_cpu_time,
                             max_real_time=self._spj_max_real_time,
                             max_memory=self._max_memory * 3,
                             max_stack=128 * 1024 * 1024,
                             max_output_size=16 * 1024 * 1024,
                             max_process_number=_max_process_number(),
                             exe_path=command[0],
                             input_path=in_file_path,
                             # messages of testlib contain parts of the answer, and nobody reads them
                             output_path=os.devnull,
                             error_path=os.devnull,
                             args=command[1::],
                             env=["PATH=" + os.environ.get("PATH", "")],
                             log_path=JUDGER_RUN_LOG_PATH,
                             seccomp_rule_name=seccomp_rule_name,
                             uid=uid,
                             gid=uid,
                             exclusive_uid=1,
                             cwd=spj_dir)

        if result["result"] == _judger.RESULT_SUCCESS or \
                (result["result"] == _judger.RESULT_RUNTIME_ERROR and
                 result["exit_code"] in [SPJ_WA, SPJ_PE, SPJ_ERROR] and result["signal"] == 0):
            return result["exit_code"]
        else:
            return SPJ_ERROR

    @staticmethod
    @contextmanager
    def _pinned(cores):
        """Threads beyond the ones the program was given cores for do not make it faster"""
        if not cores or not hasattr(os, "sched_setaffinity"):
            yield
            return
        available = os.sched_getaffinity(0)
        order = sorted(available)
        os.sched_setaffinity(0, {order[index % len(order)] for index in cores})
        try:
            yield
        finally:
            os.sched_setaffinity(0, available)

    def _judge_one(self, test_case_file_id):
        files = [os.path.join(self._submission_dir, test_case_file_id + suffix) for suffix in (".in", ".out", ".err")]
        user_output_dir = os.path.join(self._submission_dir, test_case_file_id)
        with lease_uid(UID_POOL_DIR, FIRST_RUN_UID, RUN_UID_COUNT) as uid:
            try:
                return self._judge_as(uid, test_case_file_id)
            finally:
                # do not keep the output of all test cases until the last one is finished
                for path in files:
                    if os.path.lexists(path):
                        os.remove(path)
                if os.path.isdir(user_output_dir):
                    shutil.rmtree(user_output_dir, ignore_errors=True)

    def _judge_as(self, uid, test_case_file_id):
        test_case_info = self._get_test_case_file_info(test_case_file_id)
        in_file = os.path.join(self._test_case_dir, test_case_info["input_name"])
        # the user program can not write to submission_dir itself, so these paths are safe to open
        user_output_file = os.path.join(self._submission_dir, test_case_file_id + ".out")
        # stderr is not part of the answer
        error_file = os.path.join(self._submission_dir, test_case_file_id + ".err")
        max_output_size = max(test_case_info.get("output_size", 0) * 2, MIN_OUTPUT_LIMIT)

        if self._io_mode["io_mode"] == ProblemIOMode.file:
            user_output_dir = os.path.join(self._submission_dir, str(test_case_file_id))
            own_in_file = os.path.join(user_output_dir, self._io_mode["input"])
            cwd = user_output_dir
            # stdout is not the answer either
            kwargs = {"input_path": own_in_file, "output_path": error_file, "error_path": error_file,
                      # max_output_size is only the limit of a single file
                      "writable_dir": user_output_dir,
                      "max_dir_size": max_output_size + os.path.getsize(in_file) + EXTRA_DIR_SIZE}
        else:
            own_in_file = os.path.join(self._submission_dir, test_case_file_id + ".in")
            cwd = self._submission_dir
            kwargs = {"input_path": own_in_file, "output_path": user_output_file, "error_path": error_file}

        command = self._run_config["command"].format(exe_path=self._exe_path, exe_dir=os.path.dirname(self._exe_path),
                                                     max_memory=int(self._max_memory / 1024))
        command = shlex.split(command)
        env = ["PATH=" + os.environ.get("PATH", "")] + self._env

        seccomp_rule = self._run_config["seccomp_rule"]
        if isinstance(seccomp_rule, dict):
            seccomp_rule = seccomp_rule[self._io_mode["io_mode"]]

        with cpu_slots(CPU_SLOT_DIR, psutil.cpu_count(), self._threads or 1) as slots, \
                self._pinned(slots if self._threads else None):
            # Programs may open /dev/stdin again, which needs the permission to read the file. The test case itself
            # is not readable. Copied only now, so that there are never more copies than running programs.
            if self._io_mode["io_mode"] == ProblemIOMode.file:
                os.mkdir(user_output_dir, 0o700)
                shutil.copyfile(in_file, own_in_file)
                # from here on the user program can write to it, do not touch files in it as root any more
                os.chown(user_output_dir, uid, uid)
            else:
                # programs of other test cases must not be able to read it, not even for a moment
                with open(in_file, "rb") as src, \
                        open(os.open(own_in_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400), "wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.chown(own_in_file, uid, uid)
            run_result = _judger.run(max_cpu_time=self._max_cpu_time,
                                     max_real_time=self._max_real_time,
                                     max_memory=self._max_memory,
                                     max_stack=128 * 1024 * 1024,
                                     max_output_size=max_output_size,
                                     max_process_number=_max_process_number(),
                                     exe_path=command[0],
                                     args=command[1::],
                                     env=env,
                                     log_path=JUDGER_RUN_LOG_PATH,
                                     seccomp_rule_name=seccomp_rule,
                                     uid=uid,
                                     gid=self._submission_gid,
                                     exclusive_uid=1,
                                     cwd=cwd,
                                     memory_limit_check_only=self._run_config.get("memory_limit_check_only", 0),
                                     **kwargs)
            if self._io_mode["io_mode"] != ProblemIOMode.file:
                os.remove(own_in_file)
        run_result["test_case"] = test_case_file_id

        if self._io_mode["io_mode"] == ProblemIOMode.file:
            self._collect_file_output(os.path.join(user_output_dir, self._io_mode["output"]), user_output_file, uid)

        # if progress exited normally, then we should check output result
        run_result["output_md5"] = None
        run_result["output"] = None
        if run_result["result"] == _judger.RESULT_SUCCESS:
            if not os.path.exists(user_output_file):
                run_result["result"] = _judger.RESULT_WRONG_ANSWER
            else:
                if self._test_case_info.get("spj"):
                    if not self._spj_config or not self._spj_version:
                        raise JudgeClientError("spj_config or spj_version not set")

                    # the answer is optional for a special judge
                    ans_file = None
                    if test_case_info.get("output_name"):
                        ans_file = os.path.join(self._test_case_dir, test_case_info["output_name"])
                    spj_result = self._spj(in_file_path=in_file, user_out_file_path=user_output_file,
                                           ans_file_path=ans_file)

                    if spj_result in (SPJ_WA, SPJ_PE):
                        run_result["result"] = _judger.RESULT_WRONG_ANSWER
                    elif spj_result == SPJ_ERROR:
                        run_result["result"] = _judger.RESULT_SYSTEM_ERROR
                        run_result["error"] = _judger.ERROR_SPJ_ERROR
                else:
                    try:
                        run_result["output_md5"], is_ac = self._compare_output(test_case_file_id, user_output_file)
                        # -1 == Wrong Answer
                        if not is_ac:
                            run_result["result"] = _judger.RESULT_WRONG_ANSWER
                    except BadAnswerError:
                        # e.g. ncmp is used but the answer file is not a list of integers
                        run_result["result"] = _judger.RESULT_SYSTEM_ERROR
                        run_result["error"] = _judger.ERROR_SPJ_ERROR

        if self._output:
            run_result["stderr"] = None
            for key, path in (("output", user_output_file), ("stderr", error_file)):
                try:
                    with open(path, "rb") as f:
                        run_result[key] = f.read().decode("utf-8", errors="backslashreplace")
                except Exception:
                    pass

        return run_result

    def run(self):
        tmp_result = []
        result = []
        pool = Pool(processes=psutil.cpu_count())
        try:
            for test_case_file_id, _ in self._test_case_info["test_cases"].items():
                tmp_result.append(pool.apply_async(_run, (self, test_case_file_id)))
        except Exception as e:
            raise e
        finally:
            pool.close()
            pool.join()
        for item in tmp_result:
            # exception will be raised, when get() is called
            # http://stackoverflow.com/questions/22094852/how-to-catch-exceptions-in-workers-in-multiprocessing
            result.append(item.get())
        return result
