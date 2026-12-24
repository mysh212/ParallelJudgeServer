import hashlib
import json
import logging
import re
from urllib.parse import urljoin

import requests
from django.db import close_old_connections, connection, transaction, IntegrityError
from django.db.models import F
from django.db.models.functions import Greatest

from account.models import User
from conf.models import JudgeServer
from contest.models import ContestRuleType, ACMContestRank, OIContestRank
from contest.utils import clear_contest_rank
from options.options import SysOptions
from problem.models import Problem, ProblemRuleType
from problem.utils import parse_problem_template
from submission.models import JudgeStatus, Submission
from utils.cache import get_redis
from utils.constants import CacheKey, ContestStatus

logger = logging.getLogger(__name__)

# results that do not count as a wrong attempt in the ACM contest rank
NO_PENALTY_STATUS = (JudgeStatus.COMPILE_ERROR, JudgeStatus.SYSTEM_ERROR)

TESTLIB_INCLUDE = re.compile(r"^\s*#\s*include\s*[<\"](?:[^>\"]*/)?testlib\.h[>\"]", re.M)


# 继续处理在队列中的问题
def process_pending_task():
    redis = get_redis()
    if redis.llen(CacheKey.waiting_queue):
        # 防止循环引入
        from judge.tasks import judge_task
        tmp_data = redis.rpop(CacheKey.waiting_queue)
        if tmp_data:
            data = json.loads(tmp_data.decode("utf-8"))
            judge_task.send(**data)


def refresh_connection():
    # judging takes long, the database may have closed the connection in the meantime
    if not connection.in_atomic_block:
        close_old_connections()


class ChooseJudgeServer:
    def __init__(self):
        self.server = None

    def __enter__(self) -> [JudgeServer, None]:
        with transaction.atomic():
            servers = JudgeServer.objects.select_for_update().filter(is_disabled=False).order_by("task_number")
            servers = [s for s in servers if s.status == "normal"]
            for server in servers:
                if server.task_number <= server.cpu_core * 2:
                    server.task_number = F("task_number") + 1
                    server.save(update_fields=["task_number"])
                    self.server = server
                    return server
        return None

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.server:
            refresh_connection()
            JudgeServer.objects.filter(id=self.server.id).update(
                task_number=Greatest(F("task_number") - 1, 0))


class DispatcherBase(object):
    def __init__(self):
        self.token = hashlib.sha256(SysOptions.judge_server_token.encode("utf-8")).hexdigest()

    def _request(self, url, data=None, timeout=300):
        # without a timeout a broken judge server would block this worker forever
        kwargs = {"headers": {"X-Judge-Server-Token": self.token}, "timeout": (10, timeout)}
        if data:
            kwargs["json"] = data
        try:
            return requests.post(url, **kwargs).json()
        except Exception as e:
            logger.exception(e)


class SPJCompiler(DispatcherBase):
    def __init__(self, spj_code, spj_version, spj_language):
        super().__init__()
        spj_compile_config = list(filter(lambda config: spj_language == config["name"], SysOptions.spj_languages))[0]["spj"][
            "compile"]
        self.data = {
            "src": spj_code,
            "spj_version": spj_version,
            "spj_compile_config": spj_compile_config
        }

    def compile_spj(self):
        with ChooseJudgeServer() as server:
            if not server:
                return "No available judge_server"
            result = self._request(urljoin(server.service_url, "compile_spj"), data=self.data)
            if not result:
                return "Failed to call judge server"
            if result["err"]:
                return result["data"]


class JudgeDispatcher(DispatcherBase):
    def __init__(self, submission_id, problem_id):
        super().__init__()
        # older versions did not write info for compile errors, but have counted them
        Submission.objects.filter(id=submission_id, result=JudgeStatus.COMPILE_ERROR, info={}).update(
            info={"result": JudgeStatus.COMPILE_ERROR})
        self.submission = Submission.objects.get(id=submission_id)
        self.contest_id = self.submission.contest_id
        # set if this is not the first time the submission is judged
        self.last_result = None

        if self.contest_id:
            self.problem = Problem.objects.select_related("contest").get(id=problem_id, contest_id=self.contest_id)
            self.contest = self.problem.contest
        else:
            self.problem = Problem.objects.get(id=problem_id)

    def _get_result(self, resp_data):
        error_test_case = list(filter(lambda case: case["result"] != 0, resp_data))
        # ACM模式下,多个测试点全部正确则AC，否则取第一个错误的测试点的状态
        # OI模式下, 若多个测试点全部正确则AC， 若全部错误则取第一个错误测试点状态，否则为部分正确
        if not error_test_case:
            return JudgeStatus.ACCEPTED
        elif self.problem.rule_type == ProblemRuleType.ACM or len(error_test_case) == len(resp_data):
            return error_test_case[0]["result"]
        else:
            return JudgeStatus.PARTIALLY_ACCEPTED

    def _get_counted_result(self, info):
        # The result that is part of the statistics. Submission.result may be JUDGING or the error of a failed rejudge
        if "result" in info:
            return info["result"]
        # written by an older version
        return self._get_result(info["data"]) if info.get("data") else None

    def _compute_statistic_info(self, resp_data):
        # 用时和内存占用保存为多个测试点中最长的那个
        use_real_time = self.submission.language == "pcpp"
        time_key = "real_time" if use_real_time else "cpu_time"
        self.submission.statistic_info["time_cost"] = max([x.get(time_key, x["cpu_time"]) for x in resp_data])
        self.submission.statistic_info["memory_cost"] = max([x["memory"] for x in resp_data])

        # sum up the score in OI mode
        if self.problem.rule_type == ProblemRuleType.OI:
            score = 0
            try:
                for i in range(len(resp_data)):
                    if resp_data[i]["result"] == JudgeStatus.ACCEPTED:
                        resp_data[i]["score"] = self.problem.test_case_score[i]["score"]
                        score += resp_data[i]["score"]
                    else:
                        resp_data[i]["score"] = 0
            except IndexError:
                logger.error(f"Index Error raised when summing up the score in problem {self.problem.id}")
                self.submission.statistic_info["score"] = 0
                return
            self.submission.statistic_info["score"] = score

    def _get_timeout(self):
        # The program may run for 3 times the limit and the special judge for 9 times, for every test case.
        # The rest is for compiling and for waiting until other submissions are finished.
        if not self.problem.test_case_score:
            # imported problems may not have it, so the number of test cases is unknown
            return 3000
        seconds = len(self.problem.test_case_score) * 12 * self.problem.time_limit / 1000
        return min(600 + seconds, 3000)

    def _get_spj_run_config(self, config):
        # Only testlib checkers need the answer file, others may refuse to run with a third argument
        if config and not TESTLIB_INCLUDE.search(self.problem.spj_code):
            # do not change the cached languages
            config = dict(config, command=re.sub(r"\s*\{ans_file_path\}", "", config["command"]))
        return config

    def judge(self):
        try:
            if not self._judge():
                # it is in the waiting queue
                return
        except Exception as e:
            # otherwise it would be shown as judging forever
            logger.exception(e)
            refresh_connection()
            Submission.objects.filter(id=self.submission.id).update(result=JudgeStatus.SYSTEM_ERROR)
        # 至此判题结束，尝试处理任务队列中剩余的任务
        process_pending_task()

    def _judge(self):
        """
        :return: False if there is no judge server for it now
        """
        language = self.submission.language
        sub_config = list(filter(lambda item: language == item["name"], SysOptions.languages))[0]
        spj_config = {}
        if self.problem.spj_code:
            for lang in SysOptions.spj_languages:
                if lang["name"] == self.problem.spj_language:
                    spj_config = lang["spj"]
                    break

        if language in self.problem.template:
            template = parse_problem_template(self.problem.template[language])
            code = f"{template['prepend']}\n{self.submission.code}\n{template['append']}"
        else:
            code = self.submission.code

        data = {
            "language_config": sub_config["config"],
            "src": code,
            "max_cpu_time": self.problem.time_limit,
            "max_memory": 1024 * 1024 * self.problem.memory_limit,
            "test_case_id": self.problem.test_case_id,
            "output": False,
            "spj_version": self.problem.spj_version,
            "spj_config": self._get_spj_run_config(spj_config.get("config")),
            "spj_compile_config": spj_config.get("compile"),
            "spj_src": self.problem.spj_code,
            "io_mode": self.problem.io_mode,
            "checker": self.problem.checker
        }

        with ChooseJudgeServer() as server:
            if not server:
                data = {"submission_id": self.submission.id, "problem_id": self.problem.id}
                get_redis().lpush(CacheKey.waiting_queue, json.dumps(data))
                return False
            Submission.objects.filter(id=self.submission.id).update(result=JudgeStatus.JUDGING)
            resp = self._request(urljoin(server.service_url, "/judge"), data=data, timeout=self._get_timeout())

        if not resp:
            Submission.objects.filter(id=self.submission.id).update(result=JudgeStatus.SYSTEM_ERROR)
            return True

        if resp["err"]:
            # everything else, e.g. JudgeClientError or SPJCompileError, is not the fault of the user
            if resp["err"] == "CompileError":
                self.submission.result = JudgeStatus.COMPILE_ERROR
            else:
                logger.error(f"Failed to judge submission {self.submission.id}: {resp['err']}")
                # errors are sent to Sentry, this may contain source code
                logger.warning(f"Details of submission {self.submission.id}: {resp['data']}")
                self.submission.result = JudgeStatus.SYSTEM_ERROR
            # details of internal errors are only for the log, they may contain parts of the special judge
            self.submission.statistic_info["err_info"] = resp["data"] if resp["err"] == "CompileError" else "System Error"
            self.submission.statistic_info["score"] = 0
            info = {}
        else:
            resp["data"].sort(key=lambda x: int(x["test_case"]))
            info = resp
            self._compute_statistic_info(resp["data"])
            self.submission.result = self._get_result(resp["data"])
        # a system error does not count in a contest, so that the submission can be judged again
        is_counted = not (self.contest_id and self.submission.result == JudgeStatus.SYSTEM_ERROR)
        self.submission.info = dict(info, result=self.submission.result) if is_counted else info

        # The result and the statistics belong together. The same submission may be judged twice at the same time.
        with transaction.atomic():
            self.last_result = self._get_counted_result(
                Submission.objects.select_for_update().get(id=self.submission.id).info)
            if self.contest_id and self.last_result is not None:
                # there is no rejudge of counted results in contests, but a task runs again if its worker was killed
                Submission.objects.filter(id=self.submission.id).update(result=self.last_result)
                return True
            self.submission.save(update_fields=["result", "info", "statistic_info"])
            if is_counted:
                self._update_statistics()
        return True

    def _update_statistics(self):
        if self.contest_id:
            # it may have waited in the queue until the contest was over
            if not self.contest.start_time <= self.submission.create_time <= self.contest.end_time or \
                    User.objects.get(id=self.submission.user_id).is_contest_admin(self.contest):
                logger.info(
                    "Contest debug mode, id: " + str(self.contest_id) + ", submission id: " + self.submission.id)
                return
            self.update_contest_problem_status()
            self.update_contest_rank()
        else:
            if self.last_result is not None:
                self.update_problem_status_rejudge()
            else:
                self.update_problem_status()

    def update_problem_status_rejudge(self):
        result = str(self.submission.result)
        last_result = str(self.last_result)
        problem_id = str(self.problem.id)
        with transaction.atomic():
            # update problem status
            problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
            if self.last_result == JudgeStatus.ACCEPTED:
                problem.accepted_number = max(problem.accepted_number - 1, 0)
            if self.submission.result == JudgeStatus.ACCEPTED:
                problem.accepted_number += 1
            problem_info = problem.statistic_info
            problem_info[last_result] = max(problem_info.get(last_result, 1) - 1, 0)
            problem_info[result] = problem_info.get(result, 0) + 1
            problem.save(update_fields=["accepted_number", "statistic_info"])

            profile = User.objects.select_for_update().get(id=self.submission.user_id).userprofile
            field = "acm_problems_status" if problem.rule_type == ProblemRuleType.ACM else "oi_problems_status"
            problems_status = getattr(profile, field).setdefault("problems", {})
            # there is no entry if the rule type of the problem was changed
            status = problems_status.setdefault(problem_id, {"status": None, "_id": self.problem._id})
            if status["status"] == JudgeStatus.ACCEPTED:
                if self.submission.result == JudgeStatus.ACCEPTED or self.last_result != JudgeStatus.ACCEPTED:
                    return
                # the problem is still solved if there is another accepted submission
                if Submission.objects.filter(problem_id=self.problem.id, user_id=self.submission.user_id,
                                             result=JudgeStatus.ACCEPTED).exclude(id=self.submission.id).exists():
                    return
                profile.accepted_number -= 1
            elif self.submission.result == JudgeStatus.ACCEPTED:
                profile.accepted_number += 1
            status["status"] = self.submission.result
            if problem.rule_type == ProblemRuleType.OI:
                score = self.submission.statistic_info["score"]
                # minus last time score, add this tim score
                profile.add_score(this_time_score=score, last_time_score=status.get("score"))
                status["score"] = score
            profile.save(update_fields=["accepted_number", field])

    def update_problem_status(self):
        result = str(self.submission.result)
        problem_id = str(self.problem.id)
        with transaction.atomic():
            # update problem status
            problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
            problem.submission_number += 1
            if self.submission.result == JudgeStatus.ACCEPTED:
                problem.accepted_number += 1
            problem_info = problem.statistic_info
            problem_info[result] = problem_info.get(result, 0) + 1
            problem.save(update_fields=["accepted_number", "submission_number", "statistic_info"])

            # update_userprofile
            user = User.objects.select_for_update().get(id=self.submission.user_id)
            user_profile = user.userprofile
            user_profile.submission_number += 1
            if problem.rule_type == ProblemRuleType.ACM:
                acm_problems_status = user_profile.acm_problems_status.get("problems", {})
                if problem_id not in acm_problems_status:
                    acm_problems_status[problem_id] = {"status": self.submission.result, "_id": self.problem._id}
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                elif acm_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    acm_problems_status[problem_id]["status"] = self.submission.result
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                user_profile.acm_problems_status["problems"] = acm_problems_status
                user_profile.save(update_fields=["submission_number", "accepted_number", "acm_problems_status"])

            else:
                oi_problems_status = user_profile.oi_problems_status.get("problems", {})
                score = self.submission.statistic_info["score"]
                if problem_id not in oi_problems_status:
                    user_profile.add_score(score)
                    oi_problems_status[problem_id] = {"status": self.submission.result,
                                                      "_id": self.problem._id,
                                                      "score": score}
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                elif oi_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    # minus last time score, add this time score
                    user_profile.add_score(this_time_score=score,
                                           last_time_score=oi_problems_status[problem_id]["score"])
                    oi_problems_status[problem_id]["score"] = score
                    oi_problems_status[problem_id]["status"] = self.submission.result
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                user_profile.oi_problems_status["problems"] = oi_problems_status
                user_profile.save(update_fields=["submission_number", "accepted_number", "oi_problems_status"])

    def _get_contest_submissions(self):
        # results arrive in any order, but the time of the submission counts
        return Submission.objects.filter(contest_id=self.contest_id, problem_id=self.problem.id,
                                         user_id=self.submission.user_id,
                                         create_time__range=(self.contest.start_time, self.contest.end_time))

    def _has_newer_result(self):
        return self._get_contest_submissions().filter(create_time__gt=self.submission.create_time,
                                                      info__has_key="result").exists()

    def update_contest_problem_status(self):
        with transaction.atomic():
            user = User.objects.select_for_update().get(id=self.submission.user_id)
            user_profile = user.userprofile
            problem_id = str(self.problem.id)
            if self.contest.rule_type == ContestRuleType.ACM:
                contest_problems_status = user_profile.acm_problems_status.get("contest_problems", {})
                if problem_id not in contest_problems_status:
                    contest_problems_status[problem_id] = {"status": self.submission.result, "_id": self.problem._id}
                elif contest_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    contest_problems_status[problem_id]["status"] = self.submission.result
                else:
                    # 如果已AC， 直接跳过 不计入任何计数器
                    return
                user_profile.acm_problems_status["contest_problems"] = contest_problems_status
                user_profile.save(update_fields=["acm_problems_status"])

            elif self.contest.rule_type == ContestRuleType.OI:
                contest_problems_status = user_profile.oi_problems_status.get("contest_problems", {})
                # ACM problems have no score, older versions allowed to add them to OI contests
                score = self.submission.statistic_info.get("score", 0)
                if problem_id not in contest_problems_status:
                    contest_problems_status[problem_id] = {"status": self.submission.result,
                                                           "_id": self.problem._id,
                                                           "score": score}
                elif not self._has_newer_result():
                    contest_problems_status[problem_id]["score"] = score
                    contest_problems_status[problem_id]["status"] = self.submission.result
                user_profile.oi_problems_status["contest_problems"] = contest_problems_status
                user_profile.save(update_fields=["oi_problems_status"])

            problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
            result = str(self.submission.result)
            problem_info = problem.statistic_info
            problem_info[result] = problem_info.get(result, 0) + 1
            problem.submission_number += 1
            if self.submission.result == JudgeStatus.ACCEPTED:
                problem.accepted_number += 1
            problem.save(update_fields=["submission_number", "accepted_number", "statistic_info"])

    def update_contest_rank(self):
        if self.contest.rule_type == ContestRuleType.OI or self.contest.real_time_rank or \
                self.contest.status == ContestStatus.CONTEST_ENDED:
            # before the commit somebody else could store the old rank again
            transaction.on_commit(lambda: clear_contest_rank(self.contest.id))

        def get_rank(model):
            return model.objects.select_for_update().get(user_id=self.submission.user_id, contest=self.contest)

        if self.contest.rule_type == ContestRuleType.ACM:
            model = ACMContestRank
            func = self._update_acm_contest_rank
        else:
            model = OIContestRank
            func = self._update_oi_contest_rank

        try:
            rank = get_rank(model)
        except model.DoesNotExist:
            try:
                model.objects.create(user_id=self.submission.user_id, contest=self.contest)
                rank = get_rank(model)
            except IntegrityError:
                rank = get_rank(model)
        func(rank)

    def _update_acm_contest_rank(self, rank):
        problem_id = str(self.submission.problem_id)
        old = rank.submission_info.get(problem_id) or \
            {"is_ac": False, "ac_time": 0, "error_number": 0, "is_first_ac": False}
        # keeps "checked" of the ACM helper
        info = dict(old, is_ac=False, ac_time=0, error_number=0)
        for submission in self._get_contest_submissions().order_by("create_time").only("create_time", "info"):
            result = self._get_counted_result(submission.info)
            if result == JudgeStatus.ACCEPTED:
                info["is_ac"] = True
                info["ac_time"] = (submission.create_time - self.contest.start_time).total_seconds()
                break
            if result is not None and result not in NO_PENALTY_STATUS:
                info["error_number"] += 1

        def get_time(item):
            return item["ac_time"] + item["error_number"] * 20 * 60 if item["is_ac"] else 0

        rank.total_time += get_time(info) - get_time(old)
        if not old["is_ac"]:
            rank.submission_number += 1
            if info["is_ac"]:
                rank.accepted_number += 1
                # 因前面更改过，这里需要重新获取
                problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
                if problem.accepted_number == 1:
                    info["is_first_ac"] = True
        rank.submission_info[problem_id] = info
        rank.save()

    def _update_oi_contest_rank(self, rank):
        problem_id = str(self.submission.problem_id)
        if self._has_newer_result():
            return
        current_score = self.submission.statistic_info.get("score", 0)
        last_score = rank.submission_info.get(problem_id)
        if last_score:
            rank.total_score = rank.total_score - last_score + current_score
        else:
            rank.total_score = rank.total_score + current_score
        rank.submission_info[problem_id] = current_score
        rank.save()
