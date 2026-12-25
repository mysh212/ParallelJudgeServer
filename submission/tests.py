from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest import mock

from django.test import SimpleTestCase

from problem.models import Problem, ProblemTag
from utils.api.tests import APITestCase
from utils.cache import get_redis
from utils.throttling import TokenBucket
from .models import Submission

DEFAULT_PROBLEM_DATA = {"_id": "A-110", "title": "test", "description": "<p>test</p>", "input_description": "test",
                        "output_description": "test", "time_limit": 1000, "memory_limit": 256, "difficulty": "Low",
                        "visible": True, "tags": ["test"], "languages": ["C", "C++", "Java", "Python2"], "template": {},
                        "samples": [{"input": "test", "output": "test"}], "spj": False, "spj_language": "C",
                        "spj_code": "", "test_case_id": "499b26290cc7994e0b497212e842ea85",
                        "test_case_score": [{"output_name": "1.out", "input_name": "1.in", "output_size": 0,
                                             "stripped_output_md5": "d41d8cd98f00b204e9800998ecf8427e",
                                             "input_size": 0, "score": 0}],
                        "rule_type": "ACM", "hint": "<p>test</p>", "source": "test"}

DEFAULT_SUBMISSION_DATA = {
    "problem_id": "1",
    "user_id": 1,
    "username": "test",
    "code": "xxxxxxxxxxxxxx",
    "result": -2,
    "info": {},
    "language": "C",
    "statistic_info": {}
}


# todo contest submission


class SubmissionPrepare(APITestCase):
    def _create_problem_and_submission(self):
        user = self.create_admin("test", "test123", login=False)
        problem_data = deepcopy(DEFAULT_PROBLEM_DATA)
        tags = problem_data.pop("tags")
        problem_data["created_by"] = user
        self.problem = Problem.objects.create(**problem_data)
        for tag in tags:
            tag = ProblemTag.objects.create(name=tag)
            self.problem.tags.add(tag)
        self.problem.save()
        self.submission_data = deepcopy(DEFAULT_SUBMISSION_DATA)
        self.submission_data["problem_id"] = self.problem.id
        self.submission = Submission.objects.create(**self.submission_data)


class SubmissionListTest(SubmissionPrepare):
    def setUp(self):
        self._create_problem_and_submission()
        self.create_user("123", "345")
        self.url = self.reverse("submission_list_api")

    def test_get_submission_list(self):
        self.submission.statistic_info = {"time_cost": 1, "err_info": "secret source"}
        self.submission.save()
        resp = self.client.get(self.url, data={"limit": "10"})
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["results"][0]["statistic_info"], {"time_cost": 1})


@mock.patch("submission.views.oj.judge_task.send")
class SubmissionAPITest(SubmissionPrepare):
    def setUp(self):
        self._create_problem_and_submission()
        self.user = self.create_user("123", "test123")
        # ids are used again in the next test run, but Redis is not reset
        get_redis().delete(str(self.user.id))
        self.url = self.reverse("submission_api")

    def test_create_submission(self, judge_task):
        resp = self.client.post(self.url, self.submission_data)
        self.assertSuccess(resp)
        judge_task.assert_called()

    def test_create_submission_with_wrong_language(self, judge_task):
        self.submission_data.update({"language": "Python3"})
        resp = self.client.post(self.url, self.submission_data)
        self.assertFailed(resp)
        self.assertDictEqual(resp.data, {"error": "error",
                                         "data": "Python3 is not allowed in the problem"})
        judge_task.assert_not_called()

    def test_throttling(self, judge_task):
        results = [self.client.post(self.url, self.submission_data).data for _ in range(11)]
        self.assertEqual([item["error"] for item in results[:10]], [None] * 10)
        self.assertIn("Please wait", results[10]["data"])

    def test_shared_submission_does_not_show_the_ip(self, judge_task):
        Problem.objects.filter(id=self.problem.id).update(rule_type="OI")
        Submission.objects.filter(id=self.submission.id).update(shared=True, ip="192.0.2.1")
        resp = self.client.get(self.url, {"id": self.submission.id})
        self.assertSuccess(resp)
        self.assertNotIn("192.0.2.1", resp.content.decode())


class ThrottlingTest(SimpleTestCase):
    def test_parallel_requests(self):
        redis = get_redis()
        redis.delete("throttling_test")
        self.addCleanup(redis.delete, "throttling_test")

        def consume(_):
            return TokenBucket(key="throttling_test", capacity=20, fill_rate=0.001, default_capacity=5,
                               redis_conn=redis).consume()[0]

        with ThreadPoolExecutor(20) as pool:
            self.assertEqual(sum(pool.map(consume, range(60))), 5)
