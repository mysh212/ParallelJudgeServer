# coding=utf-8
"""Integration tests, they need a running judge server (see docker-compose.example.yml)
and its token in the environment variable TOKEN"""
import json
import os
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from os import path

import requests

sys.path.append(path.dirname(path.dirname(path.abspath(__file__))))

from client.Python.client import JudgeServerClient, JudgeServerClientError  # noqa: E402
from client.Python.languages import (c_lang_config, c_lang_spj_compile, c_lang_spj_config, cpp_lang_config,  # noqa: E402
                                     go_lang_config, java_lang_config, js_lang_config, pcpp_lang_config,
                                     py3_lang_config)

MB = 1024 * 1024
AC, WA, CPU_TLE, REAL_TLE, MLE, RE = 0, -1, 1, 2, 3, 4
SIGSYS = 31

C_SUM = '#include <stdio.h>\nint main(){int a,b;scanf("%d%d",&a,&b);printf("%d\\n",a+b);return 0;}'
C_FORK = '#include <unistd.h>\n#include <stdio.h>\nint main(){if(fork()==0)return 0;printf("3\\n");return 0;}'
C_STDERR = '#include <stdio.h>\nint main(){fprintf(stderr,"debug");printf("3\\n");return 0;}'
C_FILE = ('#include <stdio.h>\nint main(){int a,b;FILE*i=fopen("input.txt","r"),*o=fopen("output.txt","w");'
          'fscanf(i,"%d%d",&a,&b);fprintf(o,"%d\\n",a+b);return 0;}')
OMP_SUM = ('#include <cstdio>\n#include <omp.h>\nint main(){int a,b,n=0;scanf("%d%d",&a,&b);\n'
           '#pragma omp parallel reduction(+:n)\nn+=1;\nprintf("%d\\n",n==4?a+b:-n);}')
JAVA_SUM = ('import java.util.Scanner;public class Main{public static void main(String[] x){'
            'Scanner s=new Scanner(System.in);System.out.println(s.nextInt()+s.nextInt());}}')
PY_SUM = "import threading\nt = threading.Thread(target=lambda: print(sum(map(int, input().split()))))\nt.start()\nt.join()"
PY_FILE = "open('output.txt', 'w').write(str(sum(map(int, open('input.txt').read().split()))))"
GO_SUM = 'package main\nimport "fmt"\nfunc main(){var a,b int;fmt.Scan(&a,&b);fmt.Println(a+b)}'
GO_FILE = ('package main\nimport ("fmt";"os")\nfunc main(){var a,b int;i,_:=os.Open("input.txt");fmt.Fscan(i,&a,&b);'
           'o,_:=os.Create("output.txt");fmt.Fprintln(o,a+b)}')
# too much to compile within the limits without the prebuilt standard library
GO_LARGE = ('package main\nimport ("encoding/json";"fmt";"go/types";"html/template";"math/big";"regexp")\n'
            'var _ = json.Marshal\nvar _ types.Type\nvar _ template.HTML\nvar _ = regexp.MustCompile("a")\n'
            'func main(){var a,b big.Int;fmt.Scan(&a,&b);fmt.Println(a.Add(&a,&b))}')
JS_SUM = "const [a,b]=require('fs').readFileSync(0,'utf8').split(' ').map(Number);console.log(a+b)"
JS_STDIN = JS_SUM.replace("0", "'/dev/stdin'")
JS_LINK = ("const p=process.cwd().split('/').slice(0,-1);"
           "require('fs').symlinkSync(p.concat('submission_'+p[p.length-1],'1.out').join('/'),'output.txt')")
SPJ_ACCEPT = "int main(){return 0;}"
TESTLIB_NCMP = """#include "testlib.h"
int main(int argc, char* argv[]) {
    registerTestlibCmd(argc, argv);
    if (inf.readInt() != 1) quitf(_fail, "wrong input");
    if (ans.readInt() != ouf.readInt()) quitf(_wa, "differ");
    quitf(_ok, "ok");
}"""
# Checks what it may do, the exit code tells which check failed (3 is not a verdict, so the result is a system error).
# At the end it kills every process of its user but itself. Sharing the user would kill the other special judges.
SPJ_ISOLATED = """#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
int main(int argc, char *argv[]) {
    char path[4096];
    gid_t groups[8];
    if (getuid() < 20000 || getuid() >= 30000 || getgid() != getuid()) return 3;
    int count = getgroups(8, groups);
    if (count < 0 || count > 1 || (count == 1 && groups[0] != getgid())) return 3;
    for (int i = 1; i <= 3; i++) if (open(argv[i], O_RDONLY) < 0) return 3;
    if (open(argv[0], O_RDONLY) < 0) return 3;
    for (int i = 0; i <= 3; i++) if (i != 2 && (open(argv[i], O_WRONLY) >= 0 || errno != EACCES)) return 3;
    strcpy(path, argv[0]);
    *strrchr(path, '/') = 0;
    if (access(path, W_OK) == 0 || access(".", W_OK) == 0 || access("/judger/spj", X_OK) == 0) return 3;
    strcpy(path, argv[2]);
    char *name = strrchr(path, '/') + 1;
    usleep(500 * 1000);
    for (int i = 1; i <= 8; i++) {
        sprintf(name, "%d.out", i);
        if (strcmp(path, argv[2]) != 0 && open(path, O_RDONLY) >= 0) return 3;
        int is_own = strcmp(path, argv[2]) == 0;
        strcat(name, ".spj/answer");
        if (!is_own && open(path, O_RDONLY) >= 0) return 3;
    }
    kill(-1, SIGKILL);
    return 0;
}"""
CPP_SPJ_COMPILE = dict(cpp_lang_config["compile"], src_name="spj-{spj_version}.cpp", exe_name="spj-{spj_version}")
TESTLIB_SPJ_CONFIG = dict(c_lang_spj_config,
                          command="{exe_path} {in_file_path} {user_out_file_path} {ans_file_path}")

CASE = [{"input": "1 2\n", "output": "3\n"}]


class NoTokenClient(JudgeServerClient):
    def _request(self, url, data=None):
        try:
            return requests.post(url, data=json.dumps(data or {}), headers={"Content-Type": "application/json"}).json()
        except Exception as e:
            raise JudgeServerClientError(str(e))


class JudgeServerTest(unittest.TestCase):
    def setUp(self):
        self.token = os.environ["TOKEN"]
        self.server_base_url = "http://127.0.0.1:12358"
        self.client = JudgeServerClient(token=self.token, server_base_url=self.server_base_url)

    def judge(self, src, config, file_io=None, **kwargs):
        """Judge a single test case, file_io is the seccomp rule to use for a File IO problem"""
        data = {"src": src, "language_config": config, "max_cpu_time": 2000, "max_memory": 256 * MB,
                "test_case": CASE, "output": True}
        data.update(kwargs)
        if file_io is not None:
            data["language_config"] = dict(config, run=dict(config["run"], seccomp_rule=file_io))
            data["io_mode"] = {"io_mode": "File IO", "input": "input.txt", "output": "output.txt"}
        resp = self.client._request(self.server_base_url + "/judge", data=data)
        self.assertIsNone(resp["err"], resp)
        self.assertEqual(len(resp["data"]), len(data["test_case"] or [None]))
        return resp["data"][0]

    def assertResult(self, result, expected):
        self.assertEqual(result["result"], expected, result)

    def test_success(self):
        data = self.client.ping()
        self.assertEqual(data["err"], None)
        self.assertEqual(data["data"]["action"], "pong")

    def test_invalid_token(self):
        client = JudgeServerClient(token="wrong token", server_base_url=self.server_base_url)
        self.assertEqual(client.ping()["err"], "TokenVerificationFailed")

    def test_no_token_header(self):
        client = NoTokenClient(token="wrong token", server_base_url=self.server_base_url)
        self.assertEqual(client.ping()["err"], "TokenVerificationFailed")

    def test_languages(self):
        for name, src, config in (("c", C_SUM, c_lang_config), ("cpp", C_SUM, cpp_lang_config),
                                  ("openmp", OMP_SUM, pcpp_lang_config), ("java", JAVA_SUM, java_lang_config),
                                  ("python", PY_SUM, py3_lang_config), ("go", GO_SUM, go_lang_config),
                                  ("js", JS_SUM, js_lang_config)):
            with self.subTest(language=name):
                self.assertResult(self.judge(src, config), AC)

    def test_go_uses_the_prebuilt_standard_library(self):
        self.assertResult(self.judge(GO_LARGE, go_lang_config), AC)

    def test_file_io_directory_is_limited(self):
        # every file is smaller than the limit of a single file, which is 16 MB
        src = ("import time\nfor i in range(%d):\n    with open('tmp%%d' %% i, 'wb') as f:\n"
               "        for _ in range(10):\n            f.write(bytes(1 << 20))\n"
               "end = time.time() + 0.5\nwhile time.time() < end:\n    pass\n") + PY_FILE
        self.assertResult(self.judge(src % 3, py3_lang_config, file_io="general_file_io"), AC)
        self.assertResult(self.judge(src % 20, py3_lang_config, file_io="general_file_io"), RE)

    def test_file_io(self):
        for name, src, config, rule in (("c", C_FILE, c_lang_config, "c_cpp_file_io"),
                                        ("openmp", C_FILE, pcpp_lang_config, "pcpp_file_io"),
                                        ("python", PY_FILE, py3_lang_config, "general_file_io"),
                                        ("go", GO_FILE, go_lang_config, "golang_file_io")):
            with self.subTest(language=name):
                self.assertResult(self.judge(src, config, file_io=rule), AC)

    def test_stdin_can_be_opened_again(self):
        self.assertResult(self.judge(JS_STDIN, js_lang_config), AC)
        self.assertResult(self.judge(JS_STDIN, js_lang_config, test_case=None, test_case_id="normal"), AC)

    def test_file_io_can_not_link_to_the_answer(self):
        self.assertResult(self.judge(JS_LINK, js_lang_config, file_io="node"), WA)

    def test_fork_is_not_allowed(self):
        for name, src, config in (("openmp", C_FORK, pcpp_lang_config),
                                  ("python", "import os\nos.fork()", py3_lang_config)):
            with self.subTest(language=name):
                result = self.judge(src, config)
                self.assertResult(result, RE)
                self.assertEqual(result["signal"], SIGSYS)

    def test_signal_is_not_a_system_error(self):
        self.assertResult(self.judge("import signal\nsignal.raise_signal(signal.SIGUSR1)", py3_lang_config), RE)

    def judge_without_rule(self, src, **kwargs):
        """Without a seccomp rule the program may do much more, the user it runs as is what limits it"""
        return self.judge(src, dict(py3_lang_config, run=dict(py3_lang_config["run"], seccomp_rule=None)), **kwargs)

    def test_leftover_processes_are_killed(self):
        spawn = ("import os, time\n"
                 "if os.fork() == 0:\n    os.setsid()\n    open('/proc/self/comm', 'w').write('leftover')\n    time.sleep(20)\n"
                 "time.sleep(0.5)\n"
                 # it does run, and there is something to kill
                 "names = []\nfor pid in filter(str.isdigit, os.listdir('/proc')):\n    try:\n"
                 "        names.append(open('/proc/' + pid + '/comm').read())\n    except OSError:\n        pass\n"
                 "print(3 if 'leftover\\n' in names else names)")
        fork_bomb = "import os\nwhile True:\n    try:\n        os.fork()\n    except OSError:\n        pass"
        probe = ("import os\nnames = []\nfor pid in filter(str.isdigit, os.listdir('/proc')):\n    try:\n"
                 "        if 20000 <= os.stat('/proc/' + pid).st_uid < 30000 and int(pid) != os.getpid():\n"
                 "            names.append(open('/proc/' + pid + '/comm').read())\n    except OSError:\n        pass\n"
                 "print(names or 3)")
        self.assertResult(self.judge_without_rule(spawn), AC)
        self.assertResult(self.judge_without_rule(probe), AC)
        self.assertNotEqual(self.judge_without_rule(fork_bomb, max_cpu_time=1000)["result"], AC)
        self.assertResult(self.judge_without_rule(probe), AC)

    def test_stopped_program_ends_in_time(self):
        # a timer continues it after the sandbox noticed that it is stopped
        src = ("import ctypes, os, signal\nlibc = ctypes.CDLL(None)\n"
               "event = (ctypes.c_int * 16)(0, 0, signal.SIGCONT, 0)\ntimer = ctypes.c_void_p()\n"
               "assert libc.timer_create(1, event, ctypes.byref(timer)) == 0\n"
               "delay = (ctypes.c_long * 4)(0, 0, 0, 300 * 10 ** 6)\n"
               "assert libc.timer_settime(timer, 0, delay, None) == 0\n"
               "os.kill(os.getpid(), signal.SIGSTOP)\nwhile True:\n    pass")
        start = time.time()
        result = self.judge_without_rule(src, max_cpu_time=1000)
        self.assertLess(time.time() - start, 6, result)
        self.assertNotEqual(result["result"], AC, result)
        # no error message, so the timer was really set
        self.assertEqual(result["stderr"], "", result)

    def test_shared_go_cache_can_not_be_changed(self):
        # The compiler gets links to these files and runs as a user of the same kind as this program
        self.assertResult(self.judge(GO_SUM, go_lang_config), AC)
        src = ("import os\nbad = []\ncount = 0\nfor root, _, files in os.walk('/judger/go-cache'):\n"
               "    for path in [root] + [os.path.join(root, name) for name in files]:\n"
               "        info = os.stat(path)\n        count += 1\n"
               "        if info.st_uid != 0 or info.st_mode & 0o022 or os.access(path, os.W_OK):\n"
               "            bad.append(path)\nprint(3 if count > 500 and not bad else (count, bad[:9]))")
        self.assertResult(self.judge_without_rule(src), AC)

    def test_programs_can_not_leave_files_behind(self):
        src = ("import os\nwritable = []\nfor path in ('/tmp', '/var/tmp', '/dev/shm', '/dev/mqueue', '/run/lock', '/judger',\n"
               "             '/judger/run', '/judger/spj', '/judger/go-cache', '/judger/uids', '/judger/slots', '/log', os.path.dirname(os.path.abspath(__file__))):\n"
               "    if os.access(path, os.W_OK):\n        writable.append(path)\n"
               # and everything else that can be found
               "for root, dirs, _ in os.walk('/'):\n    if root == '/':\n"
               "        dirs[:] = [name for name in dirs if name not in ('proc', 'sys')]\n"
               "    if os.access(root, os.W_OK):\n        writable.append(root)\nprint(writable or 3)")
        self.assertResult(self.judge_without_rule(src, max_cpu_time=10000), AC)

    def test_test_cases_are_isolated(self):
        # every test case looks for files of the other ones, and for the answer
        src = ("import os, time\nfound = []\nroot = os.path.dirname(os.path.abspath(__file__))\nend = time.time() + 1\n"
               "while time.time() < end:\n    for i in range(1, 5):\n"
               "        for name in ('%s/%d.in', '%s/%d.out', '%s/%d.err', '%s/submission_' + os.path.basename(root) + '/%d.out'):\n"
               "            if name % (root, i) == os.readlink('/proc/self/fd/0'):\n                continue\n"
               "            try:\n                open(name % (root, i)).read()\n                found.append(name)\n"
               "            except FileNotFoundError:\n"
               # only the output of a test case that is not running may be missing
               "                if 'submission' in name:\n                    found.append('no answer ' + name)\n"
               "            except PermissionError:\n                pass\nprint(found or 3)")
        resp = self.client._request(self.server_base_url + "/judge", data={
            "src": src, "language_config": py3_lang_config, "max_cpu_time": 2000, "max_memory": 256 * MB,
            "test_case": CASE * 4, "output": True})
        self.assertIsNone(resp["err"], resp)
        for result in resp["data"]:
            self.assertResult(result, AC)

    def test_java_is_sandboxed(self):
        for name, code in (("process", 'new ProcessBuilder("/bin/true").start().waitFor();'),
                           ("socket", 'new java.net.Socket("127.0.0.1", 8080);')):
            with self.subTest(name):
                src = "public class Main{public static void main(String[] x)throws Exception{%sSystem.out.println(3);}}" % code
                # without the sandbox it works, so nothing else can be the reason
                unprotected = dict(java_lang_config, run=dict(java_lang_config["run"], seccomp_rule=None))
                self.assertResult(self.judge(src, unprotected), AC)
                self.assertResult(self.judge(src, java_lang_config), RE)

    def test_memory_limit_is_enforced_while_running(self):
        # without volatile the compiler removes the memory that is never read
        src = 'int main(){for(;;){volatile char*p=new char[1<<20];for(int i=0;i<1<<20;i+=4096)p[i]=1;}}'
        result = self.judge(src, pcpp_lang_config, max_memory=128 * MB)
        self.assertResult(result, MLE)
        self.assertLess(result["memory"], 1024 * MB)

    def test_compile_error_is_truncated(self):
        src = "#define A(x) x x x x x x x x x x\nint main(){" + "\n#error " + "a" * 200000 + "\n}"
        resp = self.client.judge(src, c_lang_config, 1000, 128 * MB, test_case=CASE)
        self.assertEqual(resp["err"], "CompileError")
        self.assertLess(len(resp["data"]), 20000)
        self.assertTrue(resp["data"].endswith("\n..."))

    def test_file_names_are_checked(self):
        config = dict(c_lang_config, compile=dict(c_lang_config["compile"], src_name="../../evil.c"))
        self.assertEqual(self.client.judge(C_SUM, config, 1000, 128 * MB, test_case=CASE)["err"], "JudgeClientError")
        resp = self.client.judge(C_SUM, c_lang_config, 1000, 128 * MB, test_case_id="../test_case/normal")
        self.assertEqual(resp["err"], "JudgeClientError")

    def test_openmp_time_limit_with_many_test_cases(self):
        src = ('#include <cstdio>\n#include <omp.h>\nint main(){\n#pragma omp parallel\n'
               '{double t=omp_get_wtime();while(omp_get_wtime()-t<0.5);}\nputs("3");}')
        for limit, expected in ((1000, (AC,)), (200, (CPU_TLE, REAL_TLE))):
            with self.subTest(limit=limit):
                result = self.judge(src, pcpp_lang_config, max_cpu_time=limit, test_case=CASE * 8)
                self.assertIn(result["result"], expected, result)

    def test_large_memory_limit(self):
        self.assertResult(self.judge(C_SUM, c_lang_config, max_memory=4096 * MB), AC)

    def test_stderr_is_not_compared(self):
        result = self.judge(C_STDERR, c_lang_config)
        self.assertResult(result, AC)
        self.assertEqual(result["stderr"], "debug")

    def test_checker(self):
        src = C_SUM.replace("%d\\n", "\\n\\n%d")
        self.assertResult(self.judge(src, c_lang_config), AC)
        self.assertResult(self.judge(src, c_lang_config, checker="strict"), WA)
        self.assertResult(self.judge(src, c_lang_config, checker="wcmp"), AC)

    def test_spj(self):
        for source, version, expected in ((SPJ_ACCEPT, "accept", AC), ("int main(){return 1;}", "reject", WA)):
            with self.subTest(spj=version):
                resp = self.client.judge(C_SUM, c_lang_config, 1000, 1024 * MB, test_case_id="spj", spj_version=version,
                                         spj_config=c_lang_spj_config, spj_compile_config=c_lang_spj_compile, spj_src=source)
                self.assertIsNone(resp["err"], resp)
                self.assertResult(resp["data"][0], expected)

    def test_testlib_checker(self):
        spj = {"spj_version": "testlib", "spj_config": TESTLIB_SPJ_CONFIG, "spj_compile_config": CPP_SPJ_COMPILE,
               "spj_src": TESTLIB_NCMP}
        for name, src, expected in (("right", C_SUM, AC), ("wrong", C_SUM.replace("a+b", "a-b"), WA),
                                    ("bad format", 'int puts(const char*);int main(){puts("x");return 0;}', WA)):
            with self.subTest(output=name):
                self.assertResult(self.judge(src, c_lang_config, **spj), expected)

    def test_spjs_are_isolated(self):
        config = dict(TESTLIB_SPJ_CONFIG, seccomp_rule=None)
        compile_config = dict(c_lang_spj_compile, compile_command="/usr/bin/gcc -std=gnu99 {src_path} -o {exe_path}")
        resp = self.client.compile_spj(SPJ_ISOLATED, "isolated", compile_config)
        self.assertIsNone(resp["err"], resp)

        def judge(_):
            return self.client._request(self.server_base_url + "/judge", data={
                "src": C_SUM, "language_config": c_lang_config, "max_cpu_time": 2000, "max_memory": 256 * MB,
                "test_case": CASE * 8, "spj_version": "isolated", "spj_config": config})

        # two submissions, so that special judges run at the same time even with a single core
        with ThreadPoolExecutor(2) as executor:
            for resp in executor.map(judge, range(2)):
                self.assertIsNone(resp["err"], resp)
                self.assertEqual([result["result"] for result in resp["data"]], [AC] * 8, resp)

    def test_compile_errors(self):
        resp = self.client.judge("int main(", c_lang_config, 1000, 128 * MB, test_case=CASE)
        self.assertEqual(resp["err"], "CompileError")
        resp = self.client.compile_spj("int main(", "broken", c_lang_spj_compile)
        self.assertEqual(resp["err"], "SPJCompileError")


if __name__ == "__main__":
    unittest.main()
