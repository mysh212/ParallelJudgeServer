"""Tests JudgeClient without the native judger: _judger.run is replaced by a plain subprocess."""
import fcntl
import hashlib
import importlib.util
import inspect
import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_DIR = os.environ.get("SERVER_DIR") or os.path.join(PROJECT_DIR, "server")
sys.path.insert(0, SERVER_DIR)
sys.path.append(PROJECT_DIR)

AC, WA, SYSTEM_ERROR = 0, -1, 5


run_calls = []


def is_leased(uid):
    with open(os.path.join(fake_config.UID_POOL_DIR, str(uid - fake_config.FIRST_RUN_UID)), "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def fake_run(exe_path, args, input_path, output_path, error_path, cwd=None, **kwargs):
    run_calls.append(dict(kwargs, args=args, input_path=input_path, output_path=output_path, error_path=error_path,
                          exe_path=exe_path, cwd=cwd, leased=is_leased(kwargs["uid"])))
    with open(input_path, "rb") as stdin, open(output_path, "wb") as stdout:
        stderr = subprocess.STDOUT if error_path == output_path else open(error_path, "wb")
        code = subprocess.call([exe_path] + args, stdin=stdin, stdout=stdout, stderr=stderr, cwd=cwd)
    return {"result": 4 if code else AC, "exit_code": code, "signal": 0, "error": 0}


fake_judger = types.SimpleNamespace(
    run=fake_run, UNLIMITED=-1, RESULT_SUCCESS=AC, RESULT_WRONG_ANSWER=WA, RESULT_RUNTIME_ERROR=4,
    RESULT_SYSTEM_ERROR=SYSTEM_ERROR, ERROR_SPJ_ERROR=-11)
root_dir = tempfile.TemporaryDirectory()
fake_config = types.SimpleNamespace(
    CPU_SLOT_DIR=os.path.join(root_dir.name, "slots"), COMPILER_LOG_PATH="",
    JUDGER_WORKSPACE_BASE=root_dir.name, TEST_CASE_DIR=root_dir.name,
    JUDGER_RUN_LOG_PATH="", SPJ_EXE_DIR=os.path.join(root_dir.name, "spj"),
    # the first one is for the program, whose files have to belong to it
    FIRST_RUN_UID=os.getuid(), RUN_UID_COUNT=4, UID_POOL_DIR=os.path.join(root_dir.name, "uids"),
    GO_CACHE_DIR=os.path.join(root_dir.name, "go-cache"))
fake_flask = mock.MagicMock()
fake_flask.Flask.return_value.route.return_value = lambda f: f
os.mkdir(fake_config.SPJ_EXE_DIR)
fake_utils = types.SimpleNamespace(
    server_info=None, token="", logger=mock.Mock(),
    ProblemIOMode=types.SimpleNamespace(standard="Standard IO", file="File IO"))

with mock.patch.dict(sys.modules, {"_judger": fake_judger, "config": fake_config, "utils": fake_utils, "flask": fake_flask,
                                   "psutil": types.SimpleNamespace(cpu_count=lambda: 4)}):
    from compiler import Compiler, _get_env
    from cpu_slots import cpu_slots
    from exception import CompileError, JudgeClientError, SPJCompileError
    from judge_client import JudgeClient
    from server import JudgeServer, protect_program
    from uid_pool import lease_uid

# changing the owner of files needs root
mock.patch("os.chown").start()


class JudgeClientTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cases = os.path.join(tmp.name, "cases")
        self.work = os.path.join(tmp.name, "work")
        os.mkdir(self.cases)
        os.mkdir(self.work)

    def judge(self, script, answer, file_io=False, env=None, spj_script=None, has_answer=True, **kwargs):
        run_calls.clear()
        with open(os.path.join(self.cases, "1.in"), "wb") as f:
            f.write(b"in")
        with open(os.path.join(self.cases, "1.out"), "wb") as f:
            f.write(answer)
        with open(os.path.join(self.cases, "info"), "w") as f:
            test_case = {"input_name": "1.in"}
            if has_answer:
                test_case.update(output_name="1.out", output_size=len(answer),
                                 stripped_output_md5=hashlib.md5(answer.rstrip()).hexdigest())
            json.dump({"spj": bool(spj_script), "test_cases": {"1": test_case}}, f)
        exe = os.path.join(self.work, "main.sh")
        with open(exe, "w") as f:
            f.write(script)
        io_mode = {"io_mode": "File IO" if file_io else "Standard IO", "input": "input.txt", "output": "output.txt"}
        spj_config = None
        if spj_script:
            with open(os.path.join(fake_config.SPJ_EXE_DIR, "spj-1"), "w") as f:
                f.write(spj_script)
            spj_config = {"exe_name": "spj-{spj_version}", "seccomp_rule": None,
                          "command": "/bin/sh {exe_path} {in_file_path} {user_out_file_path} {ans_file_path}"}
        client = JudgeClient(run_config={"command": "/bin/sh {exe_path}", "seccomp_rule": None, "env": env}, exe_path=exe,
                             max_cpu_time=1000, max_memory=1 << 27, test_case_dir=self.cases,
                             submission_dir=self.work, submission_gid=os.getgid(), io_mode=io_mode,
                             spj_version="1" if spj_script else None, spj_config=spj_config,
                             output=True, **kwargs)
        return client._judge_one("1")

    def test_default_ignores_blank_lines_and_trailing_spaces(self):
        result = self.judge("printf '1 \\n\\n2\\n'", b"1\n2\n")
        self.assertEqual(result["result"], AC)

    def test_strict_keeps_the_old_behaviour(self):
        result = self.judge("printf '1\\n\\n2\\n'", b"1\n2\n", checker="strict")
        self.assertEqual(result["result"], WA)

    def test_selected_checker_is_used(self):
        self.assertEqual(self.judge("printf '1 2'", b"1\n2\n")["result"], WA)
        self.assertEqual(self.judge("printf '1 2'", b"1\n2\n", checker="wcmp")["result"], AC)

    def test_bad_answer_file_is_a_system_error(self):
        result = self.judge("printf 1", b"hello", checker="ncmp")
        self.assertEqual(result["result"], SYSTEM_ERROR)

    def test_file_io(self):
        result = self.judge("cat input.txt > output.txt", b"in\n", file_io=True)
        self.assertEqual((result["result"], result["output"]), (AC, "in"))

    def test_file_io_without_output_file(self):
        result = self.judge("true", b"in\n", file_io=True)
        self.assertEqual((result["result"], result["output"]), (WA, None))

    def test_file_io_does_not_follow_links(self):
        result = self.judge("ln -s '%s/1.out' output.txt" % self.cases, b"secret\n", file_io=True)
        self.assertEqual((result["result"], result["output"]), (WA, None))

    def test_file_io_does_not_block_on_fifo(self):
        result = self.judge("mkfifo output.txt", b"in\n", file_io=True)
        self.assertEqual(result["result"], WA)

    def test_input_is_copied_before_the_program_owns_the_directory(self):
        def chown(path, *args):
            if path == os.path.join(self.work, "1"):
                self.assertEqual(os.listdir(path), ["input.txt"])
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o700)
                checked.append(path)

        checked = []
        with mock.patch("os.chown", chown):
            self.judge("cat input.txt > output.txt", b"in", file_io=True)
        self.assertEqual(len(checked), 1)

    def test_spj_does_not_own_the_submission_directory(self):
        with mock.patch("os.chown") as chown:
            self.judge("echo 1", b"", spj_script="exit 0")
        self.assertNotIn(self.work, [call.args[0] for call in chown.call_args_list])

    def test_spj_has_its_own_user(self):
        def chown(path, *owner):
            chowned.append((os.path.basename(path), owner, len(run_calls), os.stat(path).st_mode & 0o777))

        chowned = []
        with mock.patch("os.chown", chown):
            self.judge("echo 1", b"", spj_script="exit 0")
        program, spj = run_calls
        self.assertNotEqual(spj["uid"], program["uid"])
        self.assertEqual((spj["gid"], spj["exclusive_uid"]), (spj["uid"], 1))
        self.assertGreater(spj["max_process_number"], 0)
        self.assertTrue(program["leased"] and spj["leased"])
        # it can only read what it needs, change nothing, and read the output only while it runs
        self.assertEqual({(owner, count) for _, owner, count, _ in chowned[1:-1]}, {((0, spj["uid"]), 1)})
        self.assertEqual([name for name, *_ in chowned[1:]], ["spj-1", "input", "answer", "1.out.spj", "1.out", "1.out"])
        self.assertEqual(chowned[-1], ("1.out", (0, 0), 2, 0o440))
        spj_dir = os.path.join(self.work, "1.out.spj")
        self.assertEqual((spj["cwd"], spj["input_path"]), (spj_dir, os.path.join(spj_dir, "input")))
        self.assertNotIn(self.cases, str(spj["args"]))
        self.assertEqual(os.listdir(self.work), ["main.sh"])
        self.assertFalse(is_leased(spj["uid"]) or is_leased(program["uid"]))

    def test_output_is_taken_back_if_the_spj_can_not_run(self):
        def run(**kwargs):
            if "/bin/sh" in kwargs["exe_path"] and kwargs["cwd"].endswith(".spj"):
                raise ValueError("judger failed")
            return fake_run(**kwargs)

        with mock.patch.object(fake_judger, "run", run), mock.patch("os.chown") as chown:
            self.assertRaises(ValueError, self.judge, "echo 1", b"", spj_script="exit 0")
        self.assertEqual(chown.call_args_list[-1].args[1:], (0, 0))
        self.assertEqual(os.listdir(self.work), ["main.sh"])

    def test_spj_modes(self):
        def run(**kwargs):
            if kwargs["cwd"].endswith(".spj"):
                modes.update({name: os.stat(os.path.join(kwargs["cwd"], name)).st_mode & 0o777
                              for name in [".", "../1.out"] + os.listdir(kwargs["cwd"])})
            return fake_run(**kwargs)

        modes = {}
        with mock.patch.object(fake_judger, "run", run):
            self.judge("echo 1", b"", spj_script="exit 0")
        self.assertEqual(modes, {".": 0o750, "../1.out": 0o440, "spj-1": 0o550, "input": 0o440, "answer": 0o440})

    def test_spjs_share_the_cores_with_programs(self):
        slots = mock.Mock(side_effect=cpu_slots)
        with mock.patch.dict(JudgeClient._spj.__globals__, cpu_slots=slots):
            self.judge("echo 1", b"", spj_script="exit 0")
        self.assertEqual([call.args[1:] for call in slots.call_args_list], [(4, 1), (4, 1)])

    def test_file_io_directory_is_limited(self):
        self.judge("cat input.txt > output.txt", b"in", file_io=True)
        call = run_calls[0]
        self.assertEqual(call["writable_dir"], os.path.join(self.work, "1"))
        self.assertEqual(call["writable_dir"], call["cwd"])
        self.assertEqual(call["max_dir_size"], call["max_output_size"] + len(b"in") + 64 * 1024 * 1024)
        self.judge("echo 1", b"1")
        self.assertNotIn("writable_dir", run_calls[0])

    def test_program_owns_a_copy_of_the_input(self):
        def chown(path, *owner):
            chowned.append((path, owner, os.stat(path).st_mode & 0o777))

        chowned = []
        with mock.patch("os.chown", chown):
            result = self.judge("cat /dev/stdin", b"in")
        self.assertEqual(result["result"], AC)
        copy = os.path.join(self.work, "1.in")
        self.assertEqual(chowned, [(copy, (run_calls[0]["uid"],) * 2, 0o400)])
        self.assertEqual(run_calls[0]["input_path"], copy)
        self.assertEqual(os.listdir(self.work), ["main.sh"])

    def test_file_io_does_not_leak_through_stdio(self):
        script = "ln -sf '%s/1.out' stdio.txt; printf in > output.txt" % self.cases
        self.assertNotIn("secret", str(self.judge(script, b"secret\n", file_io=True)))

    def test_stderr_is_not_part_of_the_answer(self):
        result = self.judge("echo debug >&2; echo 1", b"1\n")
        self.assertEqual((result["result"], result["output"], result["stderr"]), (AC, "1\n", "debug\n"))

    def test_program_number_of_processes_is_limited(self):
        self.judge("echo 1", b"1\n")
        self.assertGreater(run_calls[0]["max_process_number"], 0)

    def test_spj(self):
        for code, expected in ((0, AC), (1, WA), (2, WA), (3, SYSTEM_ERROR)):
            with self.subTest(exit_code=code):
                result = self.judge("echo 1", b"", spj_script="exit %d" % code)
                self.assertEqual(result["result"], expected)

    def test_spj_gets_the_answer(self):
        script = 'test "$(cat "$1") $(cat "$2") $(cat "$3")" = "%s"'
        self.assertEqual(self.judge("echo out", b"ans", spj_script=script % "in out ans")["result"], AC)
        self.assertEqual(self.judge("echo out", b"", spj_script=script % "in out ", has_answer=False)["result"], AC)

    def test_spj_limits_do_not_depend_on_openmp(self):
        limits = []
        for env in (None, ["OMP_NUM_THREADS=4"]):
            self.judge("echo 1", b"", spj_script="exit 0", env=env)
            limits.append((run_calls[1]["max_cpu_time"], run_calls[1]["max_real_time"]))
        self.assertEqual(limits, [(3000, 9000)] * 2)
        self.assertEqual((run_calls[0]["max_cpu_time"], run_calls[0]["max_real_time"]), (4000, 1000))
        # messages of the special judge may contain the answer
        self.assertEqual(run_calls[1]["output_path"], os.devnull)

    def test_nothing_is_left_behind(self):
        self.judge("echo 1; echo 2 >&2; touch a", b"in", file_io=True)
        self.assertEqual(os.listdir(self.work), ["main.sh"])
        self.assertTrue(run_calls[0]["exclusive_uid"])


class CompilerTest(unittest.TestCase):
    config = {"src_name": "{spj_version}.sh", "exe_name": "exe-{spj_version}", "max_cpu_time": 1,
              "max_real_time": 1, "max_memory": 1, "compile_command": "/bin/sh {src_path} {exe_path}"}

    def test_non_utf8_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "a")
            with open(src, "w") as f:
                f.write("printf 'bad \\244'; exit 1")
            with self.assertRaises(CompileError) as e:
                Compiler().compile(dict(self.config, env=None), src, tmp, 1, 1)
        self.assertEqual(e.exception.message, "bad \\xa4")

    def test_error_is_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "a")
            with open(src, "w") as f:
                f.write("head -c 1000000 /dev/zero | tr '\\0' a; exit 1")
            with self.assertRaises(CompileError) as e:
                Compiler().compile(self.config, src, tmp, 1, 1)
        self.assertLess(len(e.exception.message), 20000)

    def test_file_names_are_checked(self):
        for name in ("../a", "/a", "..", ""):
            with self.subTest(name=name):
                self.assertRaises(JudgeClientError, JudgeServer.compile_spj, "v", "", dict(self.config, src_name=name))
                self.assertRaises(JudgeClientError, JudgeServer.compile_spj, "v", "x", dict(self.config, exe_name=name))

    def test_go_cache_is_private(self):
        shared = os.path.join(fake_config.GO_CACHE_DIR, "00")
        os.makedirs(shared)
        with open(os.path.join(shared, "a"), "w") as f:
            f.write("std")
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "go")
            with open(script, "w") as f:
                f.write('#!/bin/sh\ncat "$GOCACHE/00/a" > out && test -f "$GOCACHE/trim.txt" && touch "$GOCACHE/00/b" $TMPDIR/c')
            os.chmod(script, 0o755)
            os.chown.reset_mock()
            config = dict(self.config, compile_command=script + " build", env=["GOCACHE=/tmp", "A=b"])
            with mock.patch.object(fake_judger, "run", side_effect=self.run_with_env):
                Compiler().compile(config, script, tmp, 1, 1)
            with open(os.path.join(tmp, "out")) as f:
                self.assertEqual(f.read(), "std")
            self.assertEqual(sorted(os.listdir(tmp)), ["go", "out"])
        self.assertEqual(os.listdir(shared), ["a"])
        # the files are the same ones, so the compiler must not own them
        self.assertNotIn("a", [os.path.basename(call.args[0]) for call in os.chown.call_args_list])

    def test_go_cache_is_linked(self):
        def run(env, **kwargs):
            cache = dict(item.split("=", 1) for item in env)["GOCACHE"]
            self.assertTrue(os.path.samefile(os.path.join(cache, "11", "b"), os.path.join(shared, "b")))
            with open(os.path.join(cache, "trim.txt")) as f:
                # go accepts a plain unix time that is less than a day old
                self.assertLess(abs(time.time() - int(f.read())), 60)
            open(kwargs["output_path"], "w").close()
            return {"result": AC}

        shared = os.path.join(fake_config.GO_CACHE_DIR, "11")
        os.makedirs(shared)
        for path in (os.path.join(shared, "b"), os.path.join(fake_config.GO_CACHE_DIR, "trim.txt")):
            with open(path, "w") as f:
                f.write("1")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fake_judger, "run", run):
            Compiler().compile(dict(self.config, compile_command="/usr/bin/go build"), "a", tmp, 1, 1)
        with open(os.path.join(fake_config.GO_CACHE_DIR, "trim.txt")) as f:
            self.assertEqual(f.read(), "1")

    def test_env_has_no_duplicates(self):
        env = _get_env({"env": ["GOCACHE=/tmp", "GOPATH=/tmp", "GOPROXY=https://example.com", "GOTMPDIR=/tmp", "A=b"]}, "/x")
        names = [item.split("=")[0] for item in env]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue({"A=b", "GOPROXY=off", "GOCACHE=/x/go-cache"} <= set(env))
        self.assertNotIn("GOTMPDIR", names)

    @staticmethod
    def run_with_env(exe_path, args, env, cwd, output_path, **kwargs):
        with open(output_path, "wb") as f:
            code = subprocess.call([exe_path] + args, env=dict(item.split("=", 1) for item in env), cwd=cwd, stdout=f, stderr=f)
        return {"result": 4 if code else AC}

    def test_judger_failure_is_not_a_compile_error(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fake_judger, "run", return_value={"result": SYSTEM_ERROR}):
            self.assertRaises(JudgeClientError, Compiler().compile, self.config, "a", tmp, 1, 1)

    def test_compile_spj(self):
        before = set(os.listdir(fake_config.SPJ_EXE_DIR))
        config = dict(self.config)
        JudgeServer.compile_spj("v1", 'echo hello > "$1"', config)
        self.assertEqual(config, self.config)
        self.assertRaises(SPJCompileError, JudgeServer.compile_spj, "v2", "exit 1", config)
        self.assertRaises(JudgeClientError, JudgeServer.compile_spj, "v3", None, config)
        # nothing but the finished program is left
        self.assertEqual(set(os.listdir(fake_config.SPJ_EXE_DIR)) - before, {"exe-v1"})

    def test_compile_spj_has_its_own_user(self):
        run_calls.clear()
        with mock.patch("os.chown") as chown:
            JudgeServer.compile_spj("v4", 'echo hello > "$1"', self.config)
        call, = run_calls
        self.assertTrue(call["leased"])
        self.assertEqual((call["gid"], call["exclusive_uid"]), (call["uid"], 1))
        # only root may enter the directory of the special judges
        self.assertEqual(os.path.dirname(call["cwd"]), fake_config.JUDGER_WORKSPACE_BASE)
        self.assertFalse(os.path.exists(call["cwd"]))
        self.assertEqual(chown.call_args_list[-1].args, (os.path.join(call["cwd"], "exe-v4"), 0, 0))
        self.assertEqual(os.stat(os.path.join(fake_config.SPJ_EXE_DIR, "exe-v4")).st_mode & 0o777, 0o500)


class JudgerBindingTest(unittest.TestCase):
    """fake_run accepts everything, the real one does not"""
    path = os.path.join(PROJECT_DIR, "Judger", "bindings", "Python", "_judger", "__init__.py")

    @unittest.skipUnless(os.path.exists(path), "the submodule Judger is missing")
    def test_arguments_exist(self):
        def run(**kwargs):
            inspect.signature(binding.run).bind(**kwargs)
            checked.append(kwargs)
            return fake_run(**kwargs)

        checked = []
        spec = importlib.util.spec_from_file_location("real_judger", self.path)
        binding = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(binding)
        case = JudgeClientTest()
        case.setUp()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(fake_judger, "run", run):
            case.judge("echo 1", b"", spj_script="exit 0")
            case.judge("cp input.txt output.txt", b"in", file_io=True)
            JudgeServer.compile_spj("v5", 'echo hello > "$1"', CompilerTest.config)
        self.assertEqual(len(checked), 4)


class ClientTest(unittest.TestCase):
    def test_go_has_enough_time_to_compile(self):
        from client.Python.languages import go_lang_config
        self.assertGreaterEqual(go_lang_config["compile"]["max_cpu_time"], 10000)
        self.assertGreaterEqual(go_lang_config["compile"]["max_real_time"], 20000)

    def test_example_token_is_not_used(self):
        for root, _, files in os.walk(os.path.join(PROJECT_DIR, "client")):
            for name in files:
                if name.endswith((".py", ".php", ".go")):
                    with self.subTest(name=name), open(os.path.join(root, name), encoding="utf-8") as f:
                        self.assertNotIn("YOUR_TOKEN_HERE", f.read())


class ProtectProgramTest(unittest.TestCase):
    def test_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "a", "b"))
            os.mkdir(os.path.join(tmp, "cases"), 0o710)
            for name, mode in (("main", 0o755), ("main.c", 0o400), ("a/Main.class", 0o644), ("cases/1.in", 0o600)):
                with open(os.path.join(tmp, name), "w"):
                    pass
                os.chmod(os.path.join(tmp, name), mode)
            os.symlink("/etc/hosts", os.path.join(tmp, "link"))
            with mock.patch("os.chown") as chown:
                protect_program(tmp, os.path.join(tmp, "cases"), 123)
            modes = {os.path.relpath(os.path.join(root, name), tmp): os.lstat(os.path.join(root, name)).st_mode & 0o777
                     for root, dirs, files in os.walk(tmp) for name in dirs + files if name != "link"}
            self.assertEqual(modes, {"a": 0o750, "a/b": 0o750, "main": 0o550, "main.c": 0o440, "a/Main.class": 0o440,
                                     "cases": 0o710, "cases/1.in": 0o600})
            self.assertEqual({call.args[1:] for call in chown.call_args_list}, {(0, 123)})
            self.assertNotIn(os.path.join(tmp, "cases"), [call.args[0] for call in chown.call_args_list])


UID_WORKER = """
import sys, time
sys.path.insert(0, sys.argv[1])
from uid_pool import lease_uid
with lease_uid(sys.argv[2], 100, 3) as uid:
    start = time.time()
    time.sleep(0.2)
    print(uid, start, time.time())
"""


class UidPoolTest(unittest.TestCase):
    def test_nobody_shares_a_uid(self):
        with tempfile.TemporaryDirectory() as tmp:
            workers = [subprocess.Popen([sys.executable, "-c", UID_WORKER, SERVER_DIR, tmp], stdout=subprocess.PIPE, text=True)
                       for _ in range(8)]
            leases = sorted(tuple(map(float, w.communicate(timeout=30)[0].split())) for w in workers)
        self.assertTrue(all(100 <= uid < 103 for uid, _, _ in leases))
        for (uid, _, end), (next_uid, start, _) in zip(leases, leases[1:]):
            if uid == next_uid:
                self.assertLessEqual(end, start)


    def test_user_is_free_after_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CompileError), lease_uid(tmp, 100, 1):
                raise CompileError("")
            with lease_uid(tmp, 100, 1) as uid:
                self.assertEqual(uid, 100)

    def test_user_of_a_dead_holder_is_not_used_again(self):
        # its programs may still run
        killed = ("import os, sys\nsys.path.insert(0, sys.argv[1])\nfrom uid_pool import lease_uid\n"
                  "with lease_uid(sys.argv[2], 100, 3) as uid:\n    print(uid, flush=True)\n    os.kill(os.getpid(), 9)")
        with tempfile.TemporaryDirectory() as tmp:
            holder = subprocess.run([sys.executable, "-c", killed, SERVER_DIR, tmp], stdout=subprocess.PIPE, timeout=30)
            self.assertEqual((holder.returncode, holder.stdout), (-9, b"100\n"))
            with self.assertRaises(SystemExit), lease_uid(tmp, 100, 3) as uid:
                self.assertEqual(uid, 101)
                raise SystemExit
            with lease_uid(tmp, 100, 3) as uid:
                self.assertEqual(uid, 102)


SLOT_WORKER = """
import sys, time
sys.path.insert(0, sys.argv[1])
from cpu_slots import cpu_slots
with cpu_slots(sys.argv[2], 4, int(sys.argv[3])):
    start = time.time()
    time.sleep(0.2)
    print(start, time.time())
"""


class CpuSlotsTest(unittest.TestCase):
    def test_never_more_than_all_cores(self):
        with tempfile.TemporaryDirectory() as tmp:
            wanted = [4, 1, 1, 2, 4, 1, 9, 3]
            workers = [subprocess.Popen([sys.executable, "-c", SLOT_WORKER, SERVER_DIR, tmp, str(n)],
                                        stdout=subprocess.PIPE, text=True) for n in wanted]
            spans = [tuple(map(float, w.communicate(timeout=30)[0].split())) for w in workers]
        for moment, _ in spans:
            used = sum(min(n, 4) for n, (start, end) in zip(wanted, spans) if start <= moment < end)
            self.assertLessEqual(used, 4)

    def test_slots_are_released_after_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError), cpu_slots(tmp, 2, 2):
                raise ValueError
            start = time.time()
            with cpu_slots(tmp, 2, 2) as indexes:
                self.assertEqual(sorted(indexes), [0, 1])
                self.assertLess(time.time() - start, 1)


if __name__ == "__main__":
    unittest.main()
