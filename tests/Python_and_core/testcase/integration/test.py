# coding=utf-8
from __future__ import print_function
import sys
import signal
import os
import resource
import unittest
import _judger

from .. import base


class IntegrationTest(base.BaseTestCase):
    def setUp(self):
        print("Running", self._testMethodName)
        self.workspace = self.init_workspace("integration")
        
    def _compile_c(self, src_name, extra_flags=None):
        return super(IntegrationTest, self)._compile_c("../../test_src/integration/" + src_name, extra_flags)

    def _compile_cpp(self, src_name):
        return super(IntegrationTest, self)._compile_cpp("../../test_src/integration/" + src_name)

    def test_args_must_be_list(self):
        with self.assertRaisesRegex(ValueError, "args must be a list"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args="12344", env=["a=b"], log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

        with self.assertRaisesRegex(ValueError, "args must be a list"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args={"k": "v"}, env=["a=b"], log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

    def test_args_item_must_be_string(self):
        with self.assertRaisesRegex(ValueError, "args item must be a string"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=["1234", 1234], env=["a=b"], log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

        with self.assertRaisesRegex(ValueError, "args item must be a string"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=["1234", None], env=["a=b"], log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

        if sys.version_info >= (3, 5):
            args = ["哈哈哈".encode("utf-8")]
        else:
            args = [u"哈哈哈"]
        with self.assertRaisesRegex(ValueError, "args item must be a string"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=args, env=["a="], log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

    def test_env_must_be_list(self):
        with self.assertRaisesRegex(ValueError, "env must be a list"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=["1234"], env="1234", log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

        with self.assertRaisesRegex(ValueError, "env must be a list"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=["1234"], env={"k": "v"}, log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

    def test_env_item_must_be_string(self):
        with self.assertRaisesRegex(ValueError, "env item must be a string"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=["1234"], env=["1234", 1234], log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

        with self.assertRaisesRegex(ValueError, "env item must be a string"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=["1234"], env=["a=b", None], log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

        if sys.version_info >= (3, 5):
            env = ["哈哈哈".encode("utf-8")]
        else:
            env = [u"哈哈哈"]
        with self.assertRaisesRegex(ValueError, "env item must be a string"):
            _judger.run(max_cpu_time=1000, max_real_time=2000,
                        max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                        max_process_number=200, max_output_size=10000, exe_path="1.out",
                        input_path="1.in", output_path="1.out", error_path="1.out",
                        args=["1234"], env=env, log_path="1.log",
                        seccomp_rule_name="1.so", uid=0, gid=0)

    def test_seccomp_rule_can_be_none(self):
        _judger.run(max_cpu_time=1000, max_real_time=2000,
                    max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                    max_process_number=200, max_output_size=10000, exe_path="/bin/ls",
                    input_path="/dev/null", output_path="/dev/null", error_path="/dev/null",
                    args=["12344"], env=["a=b"], log_path="/dev/null",
                    seccomp_rule_name="c_cpp", uid=0, gid=0)

        _judger.run(max_cpu_time=1000, max_real_time=2000,
                    max_memory=1024 * 1024 * 128, max_stack=32 * 1024 * 1024,
                    max_process_number=200, max_output_size=10000, exe_path="/bin/ls",
                    input_path="/dev/null", output_path="/dev/null", error_path="/dev/null",
                    args=["12344"], env=["a=b"], log_path="/dev/null",
                    seccomp_rule_name=None, uid=0, gid=0)
    
    def test_normal(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("normal.c")
        config["input_path"] = self.make_input("judger_test")
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        output = "judger_test\nHello world"
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual(output, self.output_content(config["output_path"]))

        config["exe_path"] = self._compile_c("math.c")
        config["input_path"] = "/dev/null"
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual("abs 1024", self.output_content(config["output_path"]))

    def test_args(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("args.c")
        config["args"] = ["test", "hehe", "000"]
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        output = "argv[0]: /tmp/integration/args\nargv[1]: test\nargv[2]: hehe\nargv[3]: 000\n"
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual(output, self.output_content(config["output_path"]))

    def test_env(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("env.c")
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        output = "judger_test\njudger\n"
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual(output, self.output_content(config["output_path"]))

    def test_real_time(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("sleep.c")
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_REAL_TIME_LIMIT_EXCEEDED)
        self.assertEqual(result["signal"], signal.SIGKILL)
        self.assertTrue(result["real_time"] >= config["max_real_time"])

    def test_cpu_time(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("while1.c")
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_CPU_TIME_LIMIT_EXCEEDED)
        self.assertEqual(result["signal"], signal.SIGKILL)
        self.assertTrue(result["cpu_time"] >= config["max_cpu_time"])

    def test_memory1(self):
        config = self.base_config
        config["max_memory"] = 64 * 1024 * 1024
        config["exe_path"] = self._compile_c("memory1.c")
        result = _judger.run(**config)
        # malloc succeeded
        self.assertTrue(result["memory"] > 80 * 1024 * 1024)
        self.assertEqual(result["result"], _judger.RESULT_MEMORY_LIMIT_EXCEEDED)

    def test_memory2(self):
        config = self.base_config
        config["max_memory"] = 64 * 1024 * 1024
        config["exe_path"] = self._compile_c("memory2.c")
        result = _judger.run(**config)
        # malloc failed, return 1
        self.assertEqual(result["exit_code"], 1)
        # malloc failed, so it should use a little memory
        self.assertTrue(result["memory"] < 12 * 1024 * 1024)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)

    def test_memory3(self):
        config = self.base_config
        config["max_memory"] = 512 * 1024 * 1024
        config["exe_path"] = self._compile_c("memory3.c")
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertTrue(result["memory"] >= 102400000 * 4)

    def test_memory4(self):
        """parent process memory should not affect child process"""
        a = ["test" for i in range(2000000)]
        # get self maxrss
        max_rss = resource.getrusage(resource.RUSAGE_SELF)[2]
        self.assertTrue(max_rss > 28000)
        result = _judger.run(**self.base_config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        # far less than this process uses, but the size of ls differs between systems
        self.assertTrue(result["memory"] < 20 * 1024 * 1024)
        del a

    def test_memory_limit_check_only(self):
        config = self.base_config
        config["memory_limit_check_only"] = 1
        config["max_memory"] = 64 * 1024 * 1024
        config["exe_path"] = self._compile_c("memory2.c")
        result = _judger.run(**config)
        # malloc succeeded, the program is killed while it uses the memory unless it is faster than the monitor
        self.assertEqual(result["exit_code"], 0)
        self.assertIn(result["signal"], [0, signal.SIGKILL])
        self.assertTrue(result["memory"] > 64 * 1024 * 1024)
        self.assertEqual(result["result"], _judger.RESULT_MEMORY_LIMIT_EXCEEDED)

    def _test_memory_monitor(self, args):
        config = self.base_config
        config["memory_limit_check_only"] = 1
        config["max_memory"] = 64 * 1024 * 1024
        config["exe_path"] = self._compile_c("memory_hog.c", ["-pthread"])
        config["args"] = args
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_MEMORY_LIMIT_EXCEEDED)
        self.assertEqual(result["signal"], signal.SIGKILL)
        self.assertTrue(result["memory"] < 256 * 1024 * 1024)
        self.assertTrue(result["real_time"] < config["max_real_time"])

    def test_memory_monitor(self):
        self._test_memory_monitor([])

    def test_memory_monitor_without_main_thread(self):
        self._test_memory_monitor(["thread"])

    def test_re1(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("re1.c")
        result = _judger.run(**config)
        # re1.c return 25
        self.assertEqual(result["exit_code"], 25)

    def test_re2(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("re2.c")
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], signal.SIGSEGV)

    def test_child_proc_cpu_time_limit(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("child_proc_cpu_time_limit.c")
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_CPU_TIME_LIMIT_EXCEEDED)

    def test_child_proc_real_time_limit(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("child_proc_real_time_limit.c")
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_REAL_TIME_LIMIT_EXCEEDED)
        self.assertEqual(result["signal"], signal.SIGKILL)

    def test_stdout_and_stderr(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("stdout_stderr.c")
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        output = "stderr\n+++++++++++++++\n--------------\nstdout\n"
        self.assertEqual(output, self.output_content(config["output_path"]))

    def test_uid_and_gid(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("uid_gid.c")
        config["output_path"] = config["error_path"] = self.output_path()
        config["uid"] = 65534
        config["gid"] = 65534
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        output = "uid=65534(nobody) gid=65534(nogroup) groups=65534(nogroup)\nuid 65534\ngid 65534\n"
        self.assertEqual(output, self.output_content(config["output_path"]))

    def test_gcc_random(self):
        config = self.base_config
        config["max_memory"] = _judger.UNLIMITED
        config["exe_path"] = "/usr/bin/gcc"
        config["args"] = ["../test_src/integration/gcc_random.c",
                          "-o", os.path.join(self.workspace, "gcc_random")]
        result = _judger.run(**config)
        self.assertTrue(result["real_time"] >= 2000)

    def test_cpp_meta(self):
        config = self.base_config
        config["exe_path"] = "/usr/bin/g++"
        config["max_memory"] = 1024 * 1024 * 1024
        config["args"] = ["../test_src/integration/cpp_meta.cpp",
                          "-o", os.path.join(self.workspace, "cpp_meta")]
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_CPU_TIME_LIMIT_EXCEEDED)
        self.assertTrue(result["cpu_time"] > 1500)
        self.assertTrue(result["real_time"] >= 2000)

    def test_output_size(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("output_size.c")
        config["max_output_size"] = 1000 * 10
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], signal.SIGXFSZ)
        with open("/tmp/fsize_test", "r") as f:
            self.assertEqual(len(f.read()), 10000)

    def test_stack_size(self):
        config = self.base_config
        config["max_memory"] = 256 * 1024 * 1024
        config["exe_path"] = self._compile_c("stack.c")
        config["output_path"] = config["error_path"] = self.output_path()

        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)

        config["max_stack"] = 128 * 1024 * 1024
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual("big stack", self.output_content(config["output_path"]))

    def test_writev(self):
        config = self.base_config
        config["exe_path"] = self._compile_cpp("writev.cpp")
        config["seccomp_rule_name"] = "c_cpp"
        config["input_path"] = self.make_input("111" * 10000 + "\n")
        config["output_path"] = config["error_path"] = self.output_path()

        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)

    def test_get_time(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("time.c")
        config["seccomp_rule_name"] = "c_cpp"

        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)

    def _test_signal(self, action, expected_signal):
        config = self.base_config
        config["exe_path"] = self._compile_c("signals.c", ["-lrt"])
        config["args"] = [action]
        # timer_create and raise are allowed there
        for rule in [None, "general"]:
            config["seccomp_rule_name"] = rule
            result = _judger.run(**config)
            self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
            self.assertEqual(result["signal"], expected_signal)
            self.assertTrue(result["real_time"] < 1000)

    def test_sigusr1_is_not_a_system_error(self):
        self._test_signal("usr1", signal.SIGUSR1)

    def test_stopped_program(self):
        self._test_signal("stop", signal.SIGKILL)

    def test_stopped_and_continued_program(self):
        self._test_signal("stop_and_continue", signal.SIGKILL)

    def test_failed_execve_is_a_system_error(self):
        config = self.base_config
        config["exe_path"] = os.path.join(self.workspace, "does_not_exist")
        # these rules also kill what is needed to write the log
        for rule in [None, "general", "c_cpp"]:
            config["seccomp_rule_name"] = rule
            self.assertEqual(_judger.run(**config)["result"], _judger.RESULT_SYSTEM_ERROR)

    def test_missing_input_is_a_system_error(self):
        config = self.base_config
        config["input_path"] = os.path.join(self.workspace, "does_not_exist")
        self.assertEqual(_judger.run(**config)["result"], _judger.RESULT_SYSTEM_ERROR)

    def test_maximum_number_of_args(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("args.c")
        config["args"] = ["a"] * 255
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual(len(self.output_content(config["output_path"]).splitlines()), 256)

    def test_leftover_process_is_killed(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("leftover.c")
        config["args"] = ["sleep"]
        for uid, exclusive_uid in [(0, 0), (self.EXCLUSIVE_UID, 0), (self.EXCLUSIVE_UID, 1)]:
            config["uid"] = config["gid"] = uid
            config["exclusive_uid"] = exclusive_uid
            config["output_path"] = config["error_path"] = self.output_path()
            result = _judger.run(**config)
            self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
            pid = int(self.output_content(config["output_path"]))
            self.assertFalse(os.path.exists("/proc/{}".format(pid)))

    def test_leftover_process_with_changing_pid_is_killed(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("leftover.c")
        config["args"] = ["run_away"]
        config["uid"] = config["gid"] = self.EXCLUSIVE_UID
        config["exclusive_uid"] = 1
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual(self.processes_of(self.EXCLUSIVE_UID), [])

    def test_exclusive_uid_must_not_be_root(self):
        config = self.base_config
        config["exclusive_uid"] = 1
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_SYSTEM_ERROR)
        self.assertEqual(result["error"], _judger.ERROR_INVALID_CONFIG)

    def _write_dir(self, mode, **kwargs):
        directory = os.path.join(self.workspace, self.rand_str())
        os.mkdir(directory)
        os.chown(directory, self.EXCLUSIVE_UID, self.EXCLUSIVE_UID)
        config = self.base_config
        config["exe_path"] = self._compile_c("write_dir.c")
        config["args"] = [mode]
        config["uid"] = config["gid"] = self.EXCLUSIVE_UID
        config["exclusive_uid"] = 1
        config["seccomp_rule_name"] = "general_file_io"
        # the default is relative to cwd
        config["log_path"] = "/dev/null"
        config["cwd"] = config["writable_dir"] = directory
        config["max_dir_size"] = 2 * 1024 * 1024
        config.update(kwargs)
        return _judger.run(**config)

    def test_directory_within_limit(self):
        self.assertEqual(self._write_dir("small")["result"], _judger.RESULT_SUCCESS)

    def test_directory_without_limit(self):
        for kwargs in [{"max_dir_size": _judger.UNLIMITED}, {"writable_dir": None}]:
            self.assertEqual(self._write_dir("large", **kwargs)["result"], _judger.RESULT_SUCCESS)

    def test_directory_limit(self):
        for mode in ["large", "subdirectory", "many_files", "deep"]:
            result = self._write_dir(mode)
            self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR, mode)
            self.assertEqual(result["signal"], signal.SIGXFSZ, mode)

    def test_directory_limit_counts_blocks(self):
        if self._write_dir("beyond_end", max_dir_size=_judger.UNLIMITED)["exit_code"] == 100:
            raise unittest.SkipTest("fallocate is not supported by the file system")
        result = self._write_dir("beyond_end")
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], signal.SIGXFSZ)

    def test_directory_limit_while_running(self):
        # also without any other limit that needs the monitor
        for max_real_time in [3000, _judger.UNLIMITED]:
            result = self._write_dir("large_and_sleep", max_real_time=max_real_time)
            self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
            self.assertEqual(result["signal"], signal.SIGXFSZ)
            self.assertTrue(result["real_time"] < 1500)

    def test_directory_options(self):
        for kwargs in [{"writable_dir": "/does/not/exist"}, {"writable_dir": "/etc/passwd"}, {"max_dir_size": 0}]:
            result = self._write_dir("small", **kwargs)
            self.assertEqual(result["result"], _judger.RESULT_SYSTEM_ERROR)
            self.assertEqual(result["error"], _judger.ERROR_INVALID_CONFIG)
        with self.assertRaisesRegex(ValueError, "writable_dir must be a string or None"):
            self._write_dir("small", writable_dir=1)
        with self.assertRaisesRegex(ValueError, "max_dir_size must be a int"):
            self._write_dir("small", max_dir_size=None)
