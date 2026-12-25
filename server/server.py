import hashlib
import hmac
import json
import os
import re
import shutil
import stat
import tempfile
import uuid

from flask import Flask, request, Response

from checker import CHECKERS, DEFAULT_CHECKER
from compiler import Compiler
from config import (JUDGER_WORKSPACE_BASE, SPJ_EXE_DIR, FIRST_RUN_UID, RUN_UID_COUNT, TEST_CASE_DIR,
                    UID_POOL_DIR)
from exception import TokenVerificationFailed, CompileError, SPJCompileError, JudgeClientError
from judge_client import JudgeClient
from uid_pool import lease_uid
from utils import server_info, logger, token, ProblemIOMode

app = Flask(__name__)
DEBUG = os.environ.get("judger_debug") == "1"
app.debug = DEBUG


class InitSubmissionEnv(object):
    def __init__(self, judger_workspace, submission_id, uid, init_test_case_dir=False):
        self.uid = uid
        self.work_dir = os.path.join(judger_workspace, submission_id)
        self.init_test_case_dir = init_test_case_dir
        if init_test_case_dir:
            self.test_case_dir = os.path.join(self.work_dir, "submission_" + submission_id)
        else:
            self.test_case_dir = None

    def __enter__(self):
        try:
            os.mkdir(self.work_dir)
            if self.init_test_case_dir:
                os.mkdir(self.test_case_dir)
                # programs and special judges only get copies
                os.chmod(self.test_case_dir, 0o700)
            # only for the compiler, see protect_program
            os.chown(self.work_dir, self.uid, self.uid)
            os.chmod(self.work_dir, 0o700)
        except Exception as e:
            logger.exception(e)
            raise JudgeClientError("failed to create runtime dir")
        return self.work_dir, self.test_case_dir

    def __exit__(self, exc_type, exc_val, exc_tb):
        if not DEBUG:
            try:
                shutil.rmtree(self.work_dir)
            except Exception as e:
                # not an error of the submission, otherwise programs could choose to get no verdict
                logger.exception(e)


def check_file_names(*names):
    # these are written by root
    for name in names:
        if os.path.basename(name) != name or name in ("", ".", ".."):
            raise JudgeClientError("%r is not a plain file name" % name)


def protect_program(submission_dir, test_case_dir, uid):
    """
    After compiling, the files belong to root and only the group of the submission may read them.
    From now on no user program can write to submission_dir, so root may open files in it.
    """
    for root, dirs, files in os.walk(submission_dir):
        if root == submission_dir and test_case_dir:
            dirs.remove(os.path.basename(test_case_dir))
        for name in dirs + files:
            path = os.path.join(root, name)
            mode = os.lstat(path).st_mode
            os.chown(path, 0, uid, follow_symlinks=False)
            if stat.S_ISDIR(mode):
                os.chmod(path, 0o750)
            elif stat.S_ISREG(mode):
                os.chmod(path, 0o550 if mode & stat.S_IXUSR else 0o440)
    os.chown(submission_dir, 0, uid)
    # special judges need to reach the output
    os.chmod(submission_dir, 0o711)


class JudgeServer:
    @classmethod
    def ping(cls):
        data = server_info()
        data["action"] = "pong"
        return data

    @classmethod
    def judge(cls, language_config, src, max_cpu_time, max_memory, test_case_id=None, test_case=None,
              spj_version=None, spj_config=None, spj_compile_config=None, spj_src=None, output=False,
              io_mode=None, checker=None):
        if not io_mode:
            io_mode = {"io_mode": ProblemIOMode.standard}

        if not (test_case or test_case_id) or (test_case and test_case_id):
            raise JudgeClientError("invalid parameter")
        if test_case_id and not re.fullmatch(r"[A-Za-z0-9_-]+", str(test_case_id)):
            raise JudgeClientError("invalid test_case_id")

        checker = checker or DEFAULT_CHECKER
        if not isinstance(checker, str) or checker not in CHECKERS:
            raise JudgeClientError("unknown checker, available checkers: " + ", ".join(CHECKERS))
        # init
        compile_config = language_config.get("compile")
        run_config = language_config["run"]
        submission_id = uuid.uuid4().hex
        if compile_config:
            check_file_names(compile_config["src_name"], compile_config["exe_name"])
        else:
            check_file_names(run_config["exe_name"])

        is_spj = spj_version and spj_config

        if is_spj:
            spj_exe_path = os.path.join(SPJ_EXE_DIR, spj_config["exe_name"].format(spj_version=spj_version))
            # spj src has not been compiled
            if not os.path.isfile(spj_exe_path):
                logger.warning("%s does not exists, spj src will be recompiled", spj_exe_path)
                cls.compile_spj(spj_version=spj_version, src=spj_src,
                                spj_compile_config=spj_compile_config)

        init_test_case_dir = bool(test_case)
        with lease_uid(UID_POOL_DIR, FIRST_RUN_UID, RUN_UID_COUNT) as uid, \
                InitSubmissionEnv(JUDGER_WORKSPACE_BASE, submission_id=str(submission_id), uid=uid,
                                  init_test_case_dir=init_test_case_dir) as dirs:
            submission_dir, test_case_dir = dirs
            test_case_dir = test_case_dir or os.path.join(TEST_CASE_DIR, test_case_id)

            if compile_config:
                src_path = os.path.join(submission_dir, compile_config["src_name"])

                # write source code into file
                with open(src_path, "w", encoding="utf-8") as f:
                    f.write(src)
                os.chown(src_path, uid, uid)
                os.chmod(src_path, 0o400)

                # compile source code, return exe file path
                exe_path = Compiler().compile(compile_config=compile_config,
                                              src_path=src_path,
                                              output_dir=submission_dir,
                                              uid=uid, gid=uid, exclusive_uid=True)
            else:
                exe_path = os.path.join(submission_dir, run_config["exe_name"])
                with open(exe_path, "w", encoding="utf-8") as f:
                    f.write(src)
            protect_program(submission_dir, test_case_dir if init_test_case_dir else None, uid)

            if init_test_case_dir:
                info = {"test_case_number": len(test_case), "spj": is_spj, "test_cases": {}}
                # write test case
                for index, item in enumerate(test_case):
                    index += 1
                    item_info = {}

                    input_name = str(index) + ".in"
                    item_info["input_name"] = input_name
                    input_data = item["input"].encode("utf-8")
                    item_info["input_size"] = len(input_data)

                    with open(os.path.join(test_case_dir, input_name), "wb") as f:
                        f.write(input_data)
                    if not is_spj or item.get("output") is not None:
                        output_name = str(index) + ".out"
                        item_info["output_name"] = output_name
                        output_data = item["output"].encode("utf-8")
                        item_info["output_md5"] = hashlib.md5(output_data).hexdigest()
                        item_info["output_size"] = len(output_data)
                        item_info["stripped_output_md5"] = hashlib.md5(output_data.rstrip()).hexdigest()

                        with open(os.path.join(test_case_dir, output_name), "wb") as f:
                            f.write(output_data)
                    info["test_cases"][index] = item_info
                with open(os.path.join(test_case_dir, "info"), "w") as f:
                    json.dump(info, f)

            judge_client = JudgeClient(run_config=language_config["run"],
                                       exe_path=exe_path,
                                       max_cpu_time=max_cpu_time,
                                       max_memory=max_memory,
                                       test_case_dir=test_case_dir,
                                       submission_dir=submission_dir,
                                       submission_gid=uid,
                                       spj_version=spj_version,
                                       spj_config=spj_config,
                                       output=output,
                                       io_mode=io_mode,
                                       checker=checker)
            run_result = judge_client.run()

            return run_result

    @classmethod
    def compile_spj(cls, spj_version, src, spj_compile_config):
        if not src or not spj_compile_config:
            raise JudgeClientError("spj_src and spj_compile_config are required to compile the spj")
        spj_compile_config = dict(spj_compile_config,
                                  src_name=spj_compile_config["src_name"].format(spj_version=spj_version),
                                  exe_name=spj_compile_config["exe_name"].format(spj_version=spj_version))
        check_file_names(spj_compile_config["src_name"], spj_compile_config["exe_name"])

        # Compile in a private directory and move the finished file into place,
        # because the same spj may be compiled or used by other requests at the same time.
        with lease_uid(UID_POOL_DIR, FIRST_RUN_UID, RUN_UID_COUNT) as uid:
            work_dir = tempfile.mkdtemp(dir=JUDGER_WORKSPACE_BASE)
            try:
                os.chown(work_dir, uid, uid)
                spj_src_path = os.path.join(work_dir, spj_compile_config["src_name"])
                with open(spj_src_path, "w", encoding="utf-8") as f:
                    f.write(src)
                os.chown(spj_src_path, uid, uid)
                os.chmod(spj_src_path, 0o400)

                exe_path = Compiler().compile(compile_config=spj_compile_config,
                                              src_path=spj_src_path,
                                              output_dir=work_dir,
                                              uid=uid, gid=uid, exclusive_uid=True)
                # nobody else may read or change it, every run gets a copy
                os.chown(exe_path, 0, 0)
                os.chmod(exe_path, 0o500)
                os.replace(exe_path, os.path.join(SPJ_EXE_DIR, spj_compile_config["exe_name"]))
            # turn common CompileError into SPJCompileError
            except CompileError as e:
                raise SPJCompileError(e.message)
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)
        return "success"


@app.route('/', defaults={'path': ''})
@app.route('/<path:path>', methods=["POST"])
def server(path):
    if path in ("judge", "ping", "compile_spj"):
        _token = request.headers.get("X-Judge-Server-Token") or ""
        try:
            if not hmac.compare_digest(_token.encode("utf-8"), token.encode("utf-8")):
                raise TokenVerificationFailed("invalid token")
            try:
                data = request.json
            except Exception:
                data = {}
            ret = {"err": None, "data": getattr(JudgeServer, path)(**data)}
        except (CompileError, TokenVerificationFailed, SPJCompileError, JudgeClientError) as e:
            logger.exception(e)
            ret = {"err": e.__class__.__name__, "data": e.message}
        except Exception as e:
            logger.exception(e)
            ret = {"err": "JudgeClientError", "data": e.__class__.__name__ + " :" + str(e)}
    else:
        ret = {"err": "InvalidRequest", "data": "404"}
    return Response(json.dumps(ret), mimetype='application/json')


if DEBUG:
    logger.info("DEBUG=ON")

# gunicorn -w 4 -b 0.0.0.0:8080 server:app
if __name__ == "__main__":
    app.run(debug=DEBUG)
