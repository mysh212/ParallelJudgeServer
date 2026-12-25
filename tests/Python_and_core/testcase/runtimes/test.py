# coding=utf-8
"""Real programs with the rules of their languages. Languages that are not installed are skipped."""
import os
import shutil
import subprocess
import unittest
import _judger

from .. import base

SOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../test_src/runtimes")


class RuntimesTest(base.BaseTestCase):
    def setUp(self):
        print("Running", self._testMethodName)
        self.workspace = self.init_workspace("runtimes")

    def _find(self, name):
        path = shutil.which(name)
        if not path:
            raise unittest.SkipTest(name + " is not installed")
        return path

    def _build(self, *command):
        env = dict(os.environ, HOME=self.workspace, GOCACHE=os.path.join(self.workspace, "go-cache"),
                   GOTOOLCHAIN="local", GOPROXY="off")
        subprocess.run(command, check=True, env=env)

    def _run(self, rules, exe_path, args=(), env=(), memory_limit_check_only=1):
        # no terminating newline, the sum of 1 to 1000000 is the expected answer
        input_path = self.make_input("1000000")
        os.chown(input_path, self.EXCLUSIVE_UID, self.EXCLUSIVE_UID)
        for rule in rules:
            output_path = self.output_path()
            error_path = self.output_path()
            # the same limits as in the judge server
            result = _judger.run(max_cpu_time=10000, max_real_time=20000, max_memory=512 * 1024 * 1024,
                                 max_stack=128 * 1024 * 1024, max_output_size=16 * 1024 * 1024,
                                 max_process_number=256 + os.cpu_count() * 4,
                                 exe_path=exe_path, args=list(args),
                                 env=["PATH=" + os.environ.get("PATH", ""), "LC_ALL=en_US.UTF-8"] + list(env),
                                 input_path=input_path, output_path=output_path, error_path=error_path,
                                 log_path="/dev/null", seccomp_rule_name=rule, cwd=self.workspace,
                                 uid=self.EXCLUSIVE_UID, gid=self.EXCLUSIVE_UID, exclusive_uid=1,
                                 memory_limit_check_only=memory_limit_check_only)
            details = (rule, result, self.output_content(error_path))
            self.assertEqual(result["result"], _judger.RESULT_SUCCESS, details)
            self.assertEqual(self.output_content(output_path), "500000500000\n", details)

    def test_cpp(self):
        exe_path = os.path.join(self.workspace, "readsome")
        self._build("g++", "-O2", os.path.join(SOURCES, "readsome.cpp"), "-o", exe_path)
        self._run(["c_cpp", "c_cpp_file_io", "pcpp", "pcpp_file_io"], exe_path, memory_limit_check_only=0)

    def test_openmp(self):
        exe_path = os.path.join(self.workspace, "openmp")
        self._build("g++", "-O2", "-fopenmp", os.path.join(SOURCES, "openmp.cpp"), "-o", exe_path)
        self._run(["pcpp", "pcpp_file_io"], exe_path, env=["OMP_NUM_THREADS=4"])

    def test_python(self):
        script = shutil.copy(os.path.join(SOURCES, "solution.py"), self.workspace)
        self._run(["general", "general_file_io"], self._find("python3"), ["-BS", script], memory_limit_check_only=0)

    def test_java(self):
        java = self._find("java")
        self._build(self._find("javac"), "-d", self.workspace, os.path.join(SOURCES, "Main.java"))
        self._run(["java"], java, ["-cp", self.workspace, "-XX:MaxRAM=524288k", "Main"])

    def test_go(self):
        exe_path = os.path.join(self.workspace, "main")
        self._build(self._find("go"), "build", "-o", exe_path, os.path.join(SOURCES, "main.go"))
        self._run(["golang", "golang_file_io"], exe_path, env=["GODEBUG=madvdontneed=1"])

    def test_node(self):
        script = shutil.copy(os.path.join(SOURCES, "solution.js"), self.workspace)
        self._run(["node"], self._find("node"), [script])
