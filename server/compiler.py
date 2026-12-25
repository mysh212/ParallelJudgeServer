import _judger
import json
import os
import shlex
import shutil
import time

from config import COMPILER_LOG_PATH, GO_CACHE_DIR
from exception import CompileError, JudgeClientError


# enough to understand an error, compilers can print many megabytes
MAX_ERROR_LENGTH = 16 * 1024

# these are set below, so that compilers do not share files with other submissions
# or can not download anything. The first of two variables with the same name would win.
FIXED_ENV = ("TMPDIR", "HOME", "XDG_CONFIG_HOME", "GOCACHE", "GOPATH", "GOMODCACHE", "GOTMPDIR", "GOENV", "GOPROXY",
             "GOTOOLCHAIN")


def _get_env(compile_config, private_dir):
    configured = [item for item in compile_config.get("env") or [] if item.split("=", 1)[0] not in FIXED_ENV]
    # GOMODCACHE, GOTMPDIR and the configuration file are in GOPATH, TMPDIR and HOME by default
    return configured + ["PATH=" + os.getenv("PATH"), "TMPDIR=" + private_dir, "HOME=" + private_dir,
                         "GOCACHE=" + os.path.join(private_dir, "go-cache"),
                         "GOPATH=" + os.path.join(private_dir, "go"),
                         "GOPROXY=off", "GOTOOLCHAIN=local"]


def _link_go_cache(target, uid, gid):
    """Compiling the standard library takes longer than the time limit. Links are as good as copies, because
    the compiler runs as another user than the owner of the files and can not change them. Go never has to:
    it does not write a file again that has the right content, and ignores that it can not update its time."""
    os.mkdir(target)
    for root, _, files in os.walk(GO_CACHE_DIR):
        directory = os.path.normpath(os.path.join(target, os.path.relpath(root, GO_CACHE_DIR)))
        os.makedirs(directory, exist_ok=True)
        os.chown(directory, uid, gid)
        for name in files:
            if name != "trim.txt":
                os.link(os.path.join(root, name), os.path.join(directory, name))
    # go deletes old files from the cache unless this says that it did so within the last day
    trim_file = os.path.join(target, "trim.txt")
    with open(trim_file, "w") as f:
        f.write(str(int(time.time())))
    os.chown(trim_file, uid, gid)


class Compiler(object):
    def compile(self, compile_config, src_path, output_dir, uid, gid, exclusive_uid=False):
        """exclusive_uid: nothing else runs as uid at the moment"""
        command = compile_config["compile_command"]
        exe_path = os.path.join(output_dir, compile_config["exe_name"])
        command = command.format(src_path=src_path, exe_dir=output_dir, exe_path=exe_path)
        compiler_out = os.path.join(output_dir, "compiler.out")
        _command = shlex.split(command)

        private_dir = os.path.join(output_dir, "compiler.tmp")
        os.mkdir(private_dir, 0o700)
        os.chown(private_dir, uid, gid)
        if os.path.basename(_command[0]) == "go" and os.path.isdir(GO_CACHE_DIR):
            _link_go_cache(os.path.join(private_dir, "go-cache"), uid, gid)

        try:
            result = _judger.run(max_cpu_time=compile_config["max_cpu_time"],
                                 max_real_time=compile_config["max_real_time"],
                                 max_memory=compile_config["max_memory"],
                                 max_stack=128 * 1024 * 1024,
                                 max_output_size=20 * 1024 * 1024,
                                 max_process_number=_judger.UNLIMITED,
                                 exe_path=_command[0],
                                 # /dev/null is best, but in some system, this will call ioctl system call
                                 input_path=src_path,
                                 output_path=compiler_out,
                                 error_path=compiler_out,
                                 args=_command[1::],
                                 env=_get_env(compile_config, private_dir),
                                 log_path=COMPILER_LOG_PATH,
                                 seccomp_rule_name=None,
                                 uid=uid,
                                 gid=gid,
                                 exclusive_uid=int(exclusive_uid),
                                 cwd=output_dir)
        finally:
            shutil.rmtree(private_dir, ignore_errors=True)

        if result["result"] == _judger.RESULT_SYSTEM_ERROR:
            raise JudgeClientError("failed to run the compiler, info: %s" % json.dumps(result))
        if result["result"] != _judger.RESULT_SUCCESS:
            if os.path.exists(compiler_out):
                with open(compiler_out, encoding="utf-8", errors="backslashreplace") as f:
                    error = f.read(MAX_ERROR_LENGTH + 1).strip()
                os.remove(compiler_out)
                if len(error) > MAX_ERROR_LENGTH:
                    error = error[:MAX_ERROR_LENGTH] + "\n..."
                if error:
                    raise CompileError(error)
            raise CompileError("Compiler runtime error, info: %s" % json.dumps(result))
        else:
            os.remove(compiler_out)
            return exe_path
