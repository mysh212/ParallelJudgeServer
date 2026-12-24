# coding=utf-8
from __future__ import print_function
import _judger
import errno
import os
import signal

from .. import base


class SeccompTest(base.BaseTestCase):
    def setUp(self):
        print("Running", self._testMethodName)
        self.workspace = self.init_workspace("integration")

    def _compile_c(self, src_name, extra_flags=None):
        return super(SeccompTest, self)._compile_c("../../test_src/seccomp/" + src_name, extra_flags)

    def test_fork(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("fork.c")
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)

        # without seccomp
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)

        # with general seccomp
        config["seccomp_rule_name"] = "general"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

        # with c_cpp seccomp
        config["seccomp_rule_name"] = "c_cpp"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

    def test_execve(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("execve.c")
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        # without seccomp
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual("Helloworld\n", self.output_content(config["output_path"]))

        # with general seccomp
        config["seccomp_rule_name"] = "general"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

        # with c_cpp seccomp
        config["seccomp_rule_name"] = "c_cpp"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

    def test_write_file_using_open(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("write_file_open.c")
        config["output_path"] = config["error_path"] = self.output_path()
        path = os.path.join(self.workspace, "file1.txt")
        config["args"] = [path, "w"]
        result = _judger.run(**config)
        # without seccomp
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual("", self.output_content(path))

        # with general seccomp
        config["seccomp_rule_name"] = "general"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

        # with c_cpp seccomp
        config["seccomp_rule_name"] = "c_cpp"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

    def test_read_write_file_using_open(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("write_file_open.c")
        config["output_path"] = config["error_path"] = self.output_path()
        path = os.path.join(self.workspace, "file2.txt")
        config["args"] = [path, "w+"]
        result = _judger.run(**config)
        # without seccomp
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual("", self.output_content(path))

        # with general seccomp
        config["seccomp_rule_name"] = "general"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

        # with c_cpp seccomp
        config["seccomp_rule_name"] = "c_cpp"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

    def test_write_file_using_openat(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("write_file_openat.c")
        config["output_path"] = config["error_path"] = self.output_path()
        path = os.path.join(self.workspace, "file3.txt")
        config["args"] = [path, "w"]
        result = _judger.run(**config)
        # without seccomp
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual("", self.output_content(path))

        # with general seccomp
        config["seccomp_rule_name"] = "general"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

        # with c_cpp seccomp
        config["seccomp_rule_name"] = "c_cpp"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

    def test_read_write_file_using_openat(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("write_file_openat.c")
        config["output_path"] = config["error_path"] = self.output_path()
        path = os.path.join(self.workspace, "file4.txt")
        config["args"] = [path, "w+"]
        result = _judger.run(**config)
        # without seccomp
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        self.assertEqual("", self.output_content(path))

        # with general seccomp
        config["seccomp_rule_name"] = "general"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

        # with c_cpp seccomp
        config["seccomp_rule_name"] = "c_cpp"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

    def test_sysinfo(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("sysinfo.c")
        result = _judger.run(**config)

        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)

    def test_exceveat(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("execveat.c")
        config["output_path"] = config["error_path"] = self.output_path()
        result = _judger.run(**config)
        if "syscall not found" in self.output_content(config["output_path"]):
            print("execveat syscall not found, test ignored")
            return
        self.assertEqual(result["result"], _judger.RESULT_SUCCESS)
        
        # with general seccomp 
        config["seccomp_rule_name"] = "general"
        result = _judger.run(**config)
        self.assertEqual(result["result"], _judger.RESULT_RUNTIME_ERROR)
        self.assertEqual(result["signal"], self.BAD_SYSTEM_CALL)

    ALL_RULES = ["c_cpp", "c_cpp_file_io", "general", "general_file_io", "golang", "golang_file_io", "node", "java",
                 "pcpp", "pcpp_file_io"]

    def _run_action(self, rule, *args):
        config = self.base_config
        config["exe_path"] = os.path.join(self.workspace, "actions")
        if not os.path.exists(config["exe_path"]):
            self._compile_c("actions.c", ["-pthread"])
        config["args"] = [str(arg) for arg in args]
        config["seccomp_rule_name"] = rule
        # the size of the stack of each thread, has to fit into the memory limit
        config["max_stack"] = 8 * 1024 * 1024
        return _judger.run(**config)

    def assert_allowed(self, rule, *args):
        result = self._run_action(rule, *args)
        self.assertEqual((result["result"], result["signal"], result["exit_code"]), (_judger.RESULT_SUCCESS, 0, 0),
                         (rule, args))

    def assert_error(self, expected_errno, rule, *args):
        result = self._run_action(rule, *args)
        self.assertEqual((result["result"], result["signal"], result["exit_code"]),
                         (_judger.RESULT_RUNTIME_ERROR, 0, expected_errno), (rule, args))

    def assert_killed(self, rule, *args):
        result = self._run_action(rule, *args)
        self.assertEqual((result["result"], result["signal"]), (_judger.RESULT_RUNTIME_ERROR, self.BAD_SYSTEM_CALL),
                         (rule, args))

    def test_socket(self):
        self.assert_allowed(None, "socket")
        for rule in ["java", "general", "general_file_io"]:
            self.assert_error(errno.EACCES, rule, "socket")
        for rule in ["node", "golang", "golang_file_io", "c_cpp", "c_cpp_file_io", "pcpp", "pcpp_file_io"]:
            self.assert_killed(rule, "socket")

    def test_fork_with_all_rules(self):
        config = self.base_config
        config["exe_path"] = self._compile_c("fork.c")
        for rule in self.ALL_RULES:
            config["seccomp_rule_name"] = rule
            result = _judger.run(**config)
            self.assertEqual((result["result"], result["signal"]),
                             (_judger.RESULT_RUNTIME_ERROR, self.BAD_SYSTEM_CALL), rule)

    def test_threads(self):
        for rule in self.ALL_RULES:
            if rule.startswith("c_cpp"):
                self.assert_killed(rule, "thread")
            else:
                self.assert_allowed(rule, "thread")

    def test_prlimit(self):
        for rule in ["c_cpp", "c_cpp_file_io", "pcpp", "pcpp_file_io"]:
            # its own limits
            self.assert_allowed(rule, "prlimit", 0)
            # those of another process
            self.assert_killed(rule, "prlimit", 1)

    def test_open(self):
        existing = self.make_input("")
        for rule in self.ALL_RULES:
            self.assert_allowed(rule, "read", existing)
        for action in ["create_read_only", "write"]:
            for rule in self.ALL_RULES:
                path = self.output_path()
                if rule.endswith("_file_io") or rule in ["node", "java"]:
                    self.assert_allowed(rule, action, path)
                    self.assertTrue(os.path.exists(path))
                else:
                    self.assert_killed(rule, action, path)
                    self.assertFalse(os.path.exists(path))

    def test_shared_resources(self):
        for rule in ["general", "general_file_io", "golang", "golang_file_io", "node", "java"]:
            self.assert_error(errno.EPERM, rule, "shmget")
            self.assert_error(errno.ENOSYS, rule, "memfd_create")
        for rule in ["c_cpp", "c_cpp_file_io", "pcpp", "pcpp_file_io"]:
            self.assert_killed(rule, "shmget")
            self.assert_killed(rule, "memfd_create")

    def test_realloc_and_getrandom(self):
        for rule in self.ALL_RULES:
            for action in ["realloc", "getrandom"]:
                self.assert_allowed(rule, action)

    def test_thread_can_not_ask_the_judger_to_trace_it(self):
        # if this was allowed the judger would wait forever, even after the time limit
        for rule in ["general", "general_file_io", "golang", "golang_file_io", "node", "java"]:
            self.assert_error(errno.EPERM, rule, "trace_thread")
        for rule in ["c_cpp", "c_cpp_file_io", "pcpp", "pcpp_file_io"]:
            self.assert_killed(rule, "trace_thread")

    def test_shared_anonymous_memory(self):
        for rule in ["golang", "golang_file_io"]:
            self.assert_error(errno.EPERM, rule, "shared_memory")
        for rule in ["pcpp", "pcpp_file_io"]:
            self.assert_killed(rule, "shared_memory")

    def test_abort(self):
        for rule in ["general", "golang", "node", "java", "pcpp", "pcpp_file_io"]:
            result = self._run_action(rule, "abort")
            self.assertEqual((result["result"], result["signal"]), (_judger.RESULT_RUNTIME_ERROR, signal.SIGABRT),
                             rule)

    def test_unknown_rule_is_a_system_error(self):
        self.assertEqual(self._run_action("does_not_exist", "read", "/dev/null")["result"],
                         _judger.RESULT_SYSTEM_ERROR)
