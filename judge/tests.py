from copy import deepcopy
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from account.models import User
from conf.models import JudgeServer
from contest.models import ACMContestRank, Contest, OIContestRank
from contest.utils import clear_contest_rank, get_cached_rank
from options.options import SysOptions
from problem.models import Problem
from submission.models import JudgeStatus, Submission
from utils.api.tests import APITestCase
from utils.cache import get_redis
from utils.constants import CacheKey

from .dispatcher import ChooseJudgeServer, JudgeDispatcher, process_pending_task
from .languages import languages

TESTLIB_SPJ = '// checker\n#include "testlib.h"\nint main(int argc, char* argv[]) {}'
QDUOJ_SPJ = "#include <stdio.h>\n// no testlib.h\nint main(int argc, char* args[]) { if (argc != 3) return -1; }"


class JudgeDispatcherTest(APITestCase):
    def setUp(self):
        self.set_languages(languages)
        self.user = self.create_user("test", "test123", login=False)
        self.problem = Problem.objects.create(
            _id="1", title="t", description="d", input_description="i", output_description="o", samples=[],
            test_case_id="a", test_case_score=[{"score": 0, "input_name": "1.in", "output_name": "1.out"}],
            languages=["C"], template={}, created_by=self.user, time_limit=1000, memory_limit=256, rule_type="ACM")
        JudgeServer.objects.create(hostname="h", judger_version="1", cpu_core=1, memory_usage=1, cpu_usage=1,
                                   last_heartbeat=timezone.now(), service_url="http://judge.test")
        self.answer = {"err": None, "data": [{"cpu_time": 1, "memory": 1, "result": 0, "test_case": "1"}]}

    def set_languages(self, value):
        SysOptions.languages = value
        # it has its own cache
        type(SysOptions).spj_languages.local.__dict__.clear()

    def judge(self, contest=None):
        submission = Submission.objects.create(problem=self.problem, contest=contest, user_id=self.user.id,
                                               username=self.user.username, language="C", code="code")
        with mock.patch("judge.dispatcher.requests.post") as post:
            post.return_value.json.return_value = deepcopy(self.answer)
            JudgeDispatcher(submission.id, self.problem.id).judge()
        submission.refresh_from_db()
        return submission, post.call_args[1]

    def get_spj_command(self, code, spj_language="C++"):
        Problem.objects.filter(id=self.problem.id).update(spj=True, spj_code=code, spj_language=spj_language,
                                                          spj_version="v")
        return self.judge()[1]["json"]["spj_config"]["command"]

    def test_accepted(self):
        submission, request = self.judge()
        self.assertEqual(submission.result, JudgeStatus.ACCEPTED)
        self.assertIsNone(request["json"]["spj_config"])
        self.assertEqual(request["json"]["checker"], "default")

    def test_only_testlib_gets_the_answer(self):
        two = "{exe_path} {in_file_path} {user_out_file_path}"
        three = two + " {ans_file_path}"
        for language in ("C", "C++"):
            self.assertEqual(self.get_spj_command(QDUOJ_SPJ, language), two)
            self.assertEqual(self.get_spj_command(TESTLIB_SPJ, language), three)
        self.assertEqual(self.get_spj_command("  #  include <lib/testlib.h>"), three)
        # the languages are cached
        self.assertEqual(SysOptions.spj_languages[0]["spj"]["config"]["command"], three)

    def test_spj_config_without_placeholder(self):
        old = deepcopy(languages)
        for item in old:
            if "spj" in item:
                item["spj"]["config"]["command"] = "{exe_path} {in_file_path} {user_out_file_path}"
        self.set_languages(old)
        self.addCleanup(self.set_languages, languages)
        for code in (QDUOJ_SPJ, TESTLIB_SPJ):
            self.assertEqual(self.get_spj_command(code), "{exe_path} {in_file_path} {user_out_file_path}")

    def test_timeout(self):
        self.assertEqual(self.judge()[1]["timeout"], (10, 612))
        Problem.objects.filter(id=self.problem.id).update(test_case_score=[])
        self.assertEqual(self.judge()[1]["timeout"], (10, 3000))

    def test_internal_error(self):
        now = timezone.now()
        admin = self.create_admin(login=False)
        contest = Contest.objects.create(title="c", description="d", real_time_rank=True, rule_type="ACM", created_by=admin,
                                         start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1))
        Problem.objects.filter(id=self.problem.id).update(contest=contest)
        self.answer = {"err": "SPJCompileError", "data": "secret special judge"}
        with self.assertLogs("judge.dispatcher", "WARNING") as logs:
            submission, _ = self.judge(contest)
        self.assertEqual(submission.result, JudgeStatus.SYSTEM_ERROR)
        self.assertEqual(submission.statistic_info["err_info"], "System Error")
        # errors go to Sentry
        self.assertNotIn("secret", "".join(record.getMessage() for record in logs.records if record.levelname == "ERROR"))
        # it does not count, but can be judged again
        self.assertFalse(ACMContestRank.objects.exists())
        self.assertEqual(Problem.objects.get().submission_number, 0)
        self.rejudge(submission, -1)
        self.assertEqual(ACMContestRank.objects.get().submission_info[str(self.problem.id)]["error_number"], 1)
        self.assertEqual(Problem.objects.get().submission_number, 1)
        # a repeated task must not take back a result that counts
        self.rejudge(submission, err="JudgeClientError")
        submission.refresh_from_db()
        self.assertEqual(submission.result, JudgeStatus.WRONG_ANSWER)

    def test_waiting_queue(self):
        get_redis().delete(CacheKey.waiting_queue)
        JudgeServer.objects.update(is_disabled=True)
        submission = Submission.objects.create(problem=self.problem, user_id=self.user.id, username="test", language="C",
                                               code="code")
        JudgeDispatcher(submission.id, self.problem.id).judge()
        with mock.patch("judge.tasks.judge_task.send") as send:
            process_pending_task()
            process_pending_task()
        send.assert_called_once_with(submission_id=submission.id, problem_id=self.problem.id)

    def test_compile_error(self):
        self.answer = {"err": "CompileError", "data": "line 1"}
        submission, _ = self.judge()
        self.assertEqual(submission.result, JudgeStatus.COMPILE_ERROR)
        self.assertEqual(submission.statistic_info["err_info"], "line 1")

    def rejudge(self, submission, *results, err=None):
        self.answer = {"err": err, "data": [{"cpu_time": 1, "memory": 1, "result": result, "test_case": str(i + 1)}
                                            for i, result in enumerate(results)]}
        with mock.patch("judge.dispatcher.requests.post") as post:
            post.return_value.json.return_value = deepcopy(self.answer)
            JudgeDispatcher(submission.id, self.problem.id).judge()
        submission.refresh_from_db()

    def assertStatistics(self, submission_number, accepted_number, info, solved):
        self.problem.refresh_from_db()
        self.assertEqual((self.problem.submission_number, self.problem.accepted_number),
                         (submission_number, accepted_number))
        self.assertEqual({k: v for k, v in self.problem.statistic_info.items() if v}, info)
        profile = User.objects.get(id=self.user.id).userprofile
        self.assertEqual((profile.submission_number, profile.accepted_number), (submission_number, solved))

    def test_rejudge_does_not_count_twice(self):
        submission, _ = self.judge()
        self.assertStatistics(1, 1, {"0": 1}, 1)
        self.rejudge(submission, 0)
        self.assertStatistics(1, 1, {"0": 1}, 1)
        # the test cases were wrong
        self.rejudge(submission, -1)
        self.assertStatistics(1, 0, {"-1": 1}, 0)
        self.rejudge(submission, err="CompileError")
        self.assertStatistics(1, 0, {"-2": 1}, 0)
        self.rejudge(submission, 0)
        self.assertStatistics(1, 1, {"0": 1}, 1)

    def test_rejudge_keeps_other_accepted_submission(self):
        first, _ = self.judge()
        self.judge()
        self.rejudge(first, -1)
        self.assertStatistics(2, 1, {"0": 1, "-1": 1}, 1)

    def test_rejudge_after_failed_rejudge(self):
        submission, _ = self.judge()
        with mock.patch("judge.dispatcher.requests.post", side_effect=OSError), self.assertLogs("judge.dispatcher"):
            JudgeDispatcher(submission.id, self.problem.id).judge()
        self.assertEqual(Submission.objects.get(id=submission.id).result, JudgeStatus.SYSTEM_ERROR)
        self.rejudge(submission, 0)
        self.assertStatistics(1, 1, {"0": 1}, 1)

    def test_rejudge_of_submissions_of_older_versions(self):
        for result, info in ((JudgeStatus.COMPILE_ERROR, {}), (JudgeStatus.WRONG_ANSWER, {"err": None, "data": [{"result": -1}]})):
            with self.subTest(result=result):
                submission, _ = self.judge()
                self.rejudge(submission, 0)
                Submission.objects.filter(id=submission.id).update(result=result, info=info)
                Problem.objects.filter(id=self.problem.id).update(submission_number=1, accepted_number=0,
                                                                  statistic_info={str(result): 1})
                User.objects.get(id=self.user.id).userprofile.__class__.objects.update(
                    submission_number=1, accepted_number=0,
                    acm_problems_status={"problems": {str(self.problem.id): {"status": result, "_id": "1"}}})
                self.rejudge(submission, 0)
                self.assertStatistics(1, 1, {"0": 1}, 1)
                submission.delete()

    def test_oi_rejudge(self):
        Problem.objects.filter(id=self.problem.id).update(rule_type="OI", test_case_score=[{"score": 30}, {"score": 70}])
        submission, _ = self.judge()
        self.rejudge(submission, 0, 0)
        self.rejudge(submission, 0, -1)
        self.assertEqual(submission.result, JudgeStatus.PARTIALLY_ACCEPTED)
        self.assertStatistics(1, 0, {"8": 1}, 0)
        self.assertEqual(User.objects.get(id=self.user.id).userprofile.total_score, 30)

    def test_same_submission_judged_twice_at_the_same_time(self):
        submission = Submission.objects.create(problem=self.problem, user_id=self.user.id, username="test", language="C",
                                               code="code")
        dispatchers = [JudgeDispatcher(submission.id, self.problem.id) for _ in range(2)]
        with mock.patch("judge.dispatcher.requests.post") as post:
            post.return_value.json.side_effect = lambda: deepcopy(self.answer)
            for item in dispatchers:
                item.judge()
        self.assertStatistics(1, 1, {"0": 1}, 1)

    def test_sharing_while_judging(self):
        submission = Submission.objects.create(problem=self.problem, user_id=self.user.id, username="test", language="C",
                                               code="code")
        dispatcher = JudgeDispatcher(submission.id, self.problem.id)
        Submission.objects.update(shared=True)
        with mock.patch("judge.dispatcher.requests.post") as post:
            post.return_value.json.return_value = deepcopy(self.answer)
            dispatcher.judge()
        submission.refresh_from_db()
        self.assertTrue(submission.shared)

    def test_unexpected_answers_do_not_block(self):
        for answer in ({"err": None, "data": []}, {"detail": "error"}, ["a"]):
            with self.subTest(answer=answer), self.assertLogs("judge.dispatcher", "ERROR"), \
                    mock.patch("judge.dispatcher.process_pending_task") as pending:
                self.answer = answer
                submission, _ = self.judge()
                self.assertEqual(submission.result, JudgeStatus.SYSTEM_ERROR)
                self.assertEqual(JudgeServer.objects.get().task_number, 0)
                pending.assert_called_once_with()

    def create_contest(self, **kwargs):
        now = timezone.now()
        data = dict(title="c", description="d", real_time_rank=True, rule_type="ACM",
                    created_by=self.create_admin(login=False), start_time=now - timedelta(hours=1),
                    end_time=now + timedelta(hours=1))
        contest = Contest.objects.create(**dict(data, **kwargs))
        Problem.objects.filter(id=self.problem.id).update(contest=contest)
        return contest

    def test_judged_after_the_end_of_the_contest(self):
        contest = self.create_contest()
        submission = Submission.objects.create(problem=self.problem, contest=contest, user_id=self.user.id,
                                               username="test", language="C", code="code")
        now = timezone.now()
        Submission.objects.update(create_time=now - timedelta(minutes=2))
        Contest.objects.update(end_time=now - timedelta(minutes=1))
        self.rejudge(submission, 0)
        self.assertEqual(ACMContestRank.objects.get(contest=contest).accepted_number, 1)
        # the task is repeated if the worker is killed before it can confirm it
        self.rejudge(submission, 0)
        self.assertEqual(ACMContestRank.objects.get(contest=contest).submission_number, 1)
        self.assertEqual(Problem.objects.get().submission_number, 1)

    def create_contest_submissions(self, contest, *minutes):
        submissions = []
        for item in minutes:
            submission = Submission.objects.create(problem=self.problem, contest=contest, user_id=self.user.id,
                                                   username="test", language="C", code="code")
            submission.create_time = contest.start_time + timedelta(minutes=item)
            submission.save()
            submissions.append(submission)
        return submissions

    def test_acm_rank_depends_on_the_time_of_submission(self):
        def get_rank():
            rank = ACMContestRank.objects.get()
            info = rank.submission_info[str(self.problem.id)]
            return (rank.accepted_number, rank.total_time, info["is_ac"], info["ac_time"], info["error_number"])

        contest = self.create_contest()
        wrong, accepted, late_wrong, late_accepted = self.create_contest_submissions(contest, 1, 10, 20, 30)
        self.rejudge(late_wrong, -1)
        self.assertEqual(get_rank(), (0, 0, False, 0, 1))
        self.rejudge(late_accepted, 0)
        self.assertEqual(get_rank(), (1, 1800 + 1200, True, 1800, 1))
        self.rejudge(accepted, 0)
        self.assertEqual(get_rank(), (1, 600, True, 600, 0))
        rank = ACMContestRank.objects.get()
        rank.submission_info[str(self.problem.id)]["checked"] = True
        rank.save()
        self.rejudge(wrong, -1)
        self.assertEqual(get_rank(), (1, 600 + 1200, True, 600, 1))
        info = ACMContestRank.objects.get().submission_info[str(self.problem.id)]
        self.assertTrue(info["checked"] and info["is_first_ac"])

    def test_oi_rank_uses_the_last_submission(self):
        contest = self.create_contest(rule_type="OI")
        Problem.objects.update(rule_type="OI", test_case_score=[{"score": 100, "input_name": "1.in",
                                                                "output_name": "1.out"}])
        first, broken, last = self.create_contest_submissions(contest, 1, 2, 3)
        self.rejudge(last, 0)
        self.rejudge(first, -1)
        # it had set the score to 0 before
        self.rejudge(broken, err="JudgeClientError")
        self.assertEqual(OIContestRank.objects.get().total_score, 100)
        self.user.refresh_from_db()
        status = User.objects.get(id=self.user.id).userprofile.oi_problems_status["contest_problems"]
        self.assertEqual(status[str(self.problem.id)]["score"], 100)

    def test_rejudge_api(self):
        contest = self.create_contest()
        submission, = self.create_contest_submissions(contest, 1)
        self.create_super_admin()
        url = self.reverse("submission_rejudge_api") + "?id=" + submission.id
        with mock.patch("submission.views.admin.judge_task.send") as send:
            for result, allowed in ((JudgeStatus.WRONG_ANSWER, False), (JudgeStatus.SYSTEM_ERROR, True)):
                Submission.objects.update(result=result)
                self.assertEqual(self.client.get(url).data["error"] is None, allowed)
                self.assertEqual(send.called, allowed)

    def test_rank_cache_is_cleared_after_the_commit(self):
        contest = self.create_contest()
        # Redis may still have the rank of an earlier run
        clear_contest_rank(contest.id)
        self.assertEqual(get_cached_rank(contest.id, lambda: ["old"]), ["old"])
        with self.captureOnCommitCallbacks() as callbacks:
            self.judge(contest)
            self.assertEqual(get_cached_rank(contest.id, lambda: ["new"]), ["old"])
        for item in callbacks:
            item()
        self.assertEqual(get_cached_rank(contest.id, lambda: ["new"]), ["new"])

    def test_result_while_the_rank_is_read(self):
        def get_rank():
            clear_contest_rank(1234)
            return ["old"]

        clear_contest_rank(1234)
        self.assertEqual(get_cached_rank(1234, get_rank), ["old"])
        self.assertEqual(get_cached_rank(1234, lambda: ["new"]), ["new"])

    def test_places_of_killed_workers(self):
        JudgeServer.objects.update(task_number=5)
        call_command("reset_task_number")
        self.assertEqual(JudgeServer.objects.get().task_number, 0)
        with ChooseJudgeServer():
            call_command("reset_task_number")
        self.assertEqual(JudgeServer.objects.get().task_number, 0)

    def test_acm_problem_in_oi_contest(self):
        contest = self.create_contest(rule_type="OI")
        submission, _ = self.judge(contest)
        self.assertEqual(submission.result, JudgeStatus.ACCEPTED)
        self.assertEqual(OIContestRank.objects.get(contest=contest).total_score, 0)


class DatabaseRestartTest(TransactionTestCase):
    def test_task_number(self):
        server = JudgeServer.objects.create(hostname="h", judger_version="1", cpu_core=1, memory_usage=1, cpu_usage=1,
                                            last_heartbeat=timezone.now())
        with ChooseJudgeServer():
            self.assertEqual(JudgeServer.objects.get(id=server.id).task_number, 1)
            other = connection.copy()
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                pid = cursor.fetchone()[0]
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_terminate_backend(%s)", [pid])
            other.close()
        self.assertEqual(JudgeServer.objects.get(id=server.id).task_number, 0)
