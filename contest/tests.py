import copy
from datetime import datetime, timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from account.models import User
from utils.api.tests import APITestCase

from .models import ACMContestRank, ContestAnnouncement, ContestRuleType, Contest, OIContestRank

DEFAULT_CONTEST_DATA = {"title": "test title", "description": "test description",
                        "start_time": timezone.localtime(timezone.now()),
                        "end_time": timezone.localtime(timezone.now()) + timedelta(days=1),
                        "rule_type": ContestRuleType.ACM,
                        "password": "123",
                        "allowed_ip_ranges": [],
                        "visible": True, "real_time_rank": True}


class ContestAdminAPITest(APITestCase):
    def setUp(self):
        self.create_super_admin()
        self.url = self.reverse("contest_admin_api")
        self.data = copy.deepcopy(DEFAULT_CONTEST_DATA)

    def test_create_contest(self):
        response = self.client.post(self.url, data=self.data)
        self.assertSuccess(response)
        return response

    def test_create_contest_with_invalid_cidr(self):
        self.data["allowed_ip_ranges"] = ["127.0.0"]
        resp = self.client.post(self.url, data=self.data)
        self.assertTrue(resp.data["data"].endswith("is not a valid cidr network"))

    def test_update_contest(self):
        id = self.test_create_contest().data["data"]["id"]
        update_data = {"id": id, "title": "update title",
                       "description": "update description",
                       "password": "12345",
                       "visible": False, "real_time_rank": False}
        data = copy.deepcopy(self.data)
        data.update(update_data)
        response = self.client.put(self.url, data=data)
        self.assertSuccess(response)
        response_data = response.data["data"]
        for k in data.keys():
            if isinstance(data[k], datetime):
                continue
            self.assertEqual(response_data[k], data[k])

    def test_get_contests(self):
        self.test_create_contest()
        response = self.client.get(self.url)
        self.assertSuccess(response)

    def test_get_one_contest(self):
        id = self.test_create_contest().data["data"]["id"]
        response = self.client.get("{}?id={}".format(self.url, id))
        self.assertSuccess(response)


class ContestAPITest(APITestCase):
    def setUp(self):
        user = self.create_admin()
        self.contest = Contest.objects.create(created_by=user, **DEFAULT_CONTEST_DATA)
        self.url = self.reverse("contest_api") + "?id=" + str(self.contest.id)

    def test_get_contest_list(self):
        url = self.reverse("contest_list_api")
        response = self.client.get(url + "?limit=10")
        self.assertSuccess(response)
        self.assertEqual(len(response.data["data"]["results"]), 1)

    def test_get_one_contest(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)

    def test_regular_user_validate_contest_password(self):
        self.create_user("test", "test123")
        url = self.reverse("contest_password_api")
        resp = self.client.post(url, {"contest_id": self.contest.id, "password": "error_password"})
        self.assertDictEqual(resp.data, {"error": "error", "data": "Wrong password or password expired"})

        resp = self.client.post(url, {"contest_id": self.contest.id, "password": DEFAULT_CONTEST_DATA["password"]})
        self.assertSuccess(resp)

    def test_longest_password(self):
        self.create_user("test", "test123")
        Contest.objects.filter(id=self.contest.id).update(password="a" * 32)
        self.assertSuccess(self.client.post(self.reverse("contest_password_api"),
                                            {"contest_id": self.contest.id, "password": "a" * 32}))

    def test_regular_user_access_contest(self):
        self.create_user("test", "test123")
        url = self.reverse("contest_access_api")
        resp = self.client.get(url + "?contest_id=" + str(self.contest.id))
        self.assertFalse(resp.data["data"]["access"])

        password_url = self.reverse("contest_password_api")
        resp = self.client.post(password_url,
                                {"contest_id": self.contest.id, "password": DEFAULT_CONTEST_DATA["password"]})
        self.assertSuccess(resp)
        resp = self.client.get(self.url)
        self.assertSuccess(resp)


class ContestAnnouncementAdminAPITest(APITestCase):
    def setUp(self):
        self.create_super_admin()
        self.url = self.reverse("contest_announcement_admin_api")
        contest_id = self.create_contest().data["data"]["id"]
        self.data = {"title": "test title", "content": "test content", "contest_id": contest_id, "visible": True}

    def create_contest(self):
        url = self.reverse("contest_admin_api")
        data = DEFAULT_CONTEST_DATA
        return self.client.post(url, data=data)

    def test_create_contest_announcement(self):
        response = self.client.post(self.url, data=self.data)
        self.assertSuccess(response)
        return response

    def test_delete_contest_announcement(self):
        id = self.test_create_contest_announcement().data["data"]["id"]
        response = self.client.delete("{}?id={}".format(self.url, id))
        self.assertSuccess(response)
        self.assertFalse(ContestAnnouncement.objects.filter(id=id).exists())

    def test_get_contest_announcements(self):
        self.test_create_contest_announcement()
        response = self.client.get(self.url + "?contest_id=" + str(self.data["contest_id"]))
        self.assertSuccess(response)

    def test_get_one_contest_announcement(self):
        id = self.test_create_contest_announcement().data["data"]["id"]
        response = self.client.get("{}?id={}".format(self.url, id))
        self.assertSuccess(response)


class ContestAnnouncementListAPITest(APITestCase):
    def setUp(self):
        self.create_super_admin()
        self.url = self.reverse("contest_announcement_api")

    def create_contest_announcements(self):
        contest_id = self.client.post(self.reverse("contest_admin_api"), data=DEFAULT_CONTEST_DATA).data["data"]["id"]
        url = self.reverse("contest_announcement_admin_api")
        self.client.post(url, data={"title": "test title1", "content": "test content1", "contest_id": contest_id})
        self.client.post(url, data={"title": "test title2", "content": "test content2", "contest_id": contest_id})
        return contest_id

    def test_get_contest_announcement_list(self):
        contest_id = self.create_contest_announcements()
        response = self.client.get(self.url, data={"contest_id": contest_id})
        self.assertSuccess(response)


class ContestRankAPITest(APITestCase):
    def setUp(self):
        user = self.create_admin()
        self.acm_contest = Contest.objects.create(created_by=user, **DEFAULT_CONTEST_DATA)
        self.create_user("test", "test123")
        self.url = self.reverse("contest_rank_api")

    def test_download_with_hidden_problem(self):
        for rule_type, model, info in (("ACM", ACMContestRank, {"is_ac": True}), ("OI", OIContestRank, 10)):
            with self.subTest(rule_type=rule_type):
                contest = Contest.objects.create(created_by=self.acm_contest.created_by,
                                                 **dict(DEFAULT_CONTEST_DATA, password=None, rule_type=rule_type))
                # the problem with this id does not exist, a hidden one is not found either
                model.objects.create(user=User.objects.get(username="test"), contest=contest, submission_info={"0": info})
                resp = self.client.get(self.url, {"contest_id": contest.id, "download_csv": "1"})
                self.assertEqual(resp["Content-Type"], "application/xlsx")


class ACMContestHelperTest(APITestCase):
    def setUp(self):
        self.owner = self.create_admin("owner", "test123", login=False)
        data = dict(DEFAULT_CONTEST_DATA, password=None)
        self.contest = Contest.objects.create(created_by=self.owner, **data)
        user = self.create_user("student", "test123", login=False)
        self.rank = ACMContestRank.objects.create(user=user, contest=self.contest, accepted_number=1,
                                                  submission_info={"1": {"is_ac": True, "ac_time": 1}})
        self.url = self.reverse("acm_contest_helper").replace("download_submissions", "contest/acm_helper")

    def check(self, contest):
        return self.client.put(self.url, data={"contest_id": contest.id, "problem_id": "1", "rank_id": self.rank.id,
                                               "checked": True})

    def test_owner(self):
        self.client.login(username="owner", password="test123")
        self.assertEqual(len(self.client.get(self.url, {"contest_id": self.contest.id}).data["data"]), 1)
        self.assertSuccess(self.check(self.contest))
        self.rank.refresh_from_db()
        self.assertTrue(self.rank.submission_info["1"]["checked"])

    def test_the_rank_is_locked(self):
        self.client.login(username="owner", password="test123")
        with CaptureQueriesContext(connection) as queries:
            self.check(self.contest)
        self.assertTrue([item for item in queries if "acm_contest_rank" in item["sql"] and "FOR UPDATE" in item["sql"]])

    def test_other_admin(self):
        other = self.create_admin("other", "test123")
        self.assertFailed(self.client.get(self.url, {"contest_id": self.contest.id}), "Contest does not exist")
        self.assertFailed(self.check(self.contest), "Contest does not exist")
        # not with the help of an own contest either
        own = Contest.objects.create(created_by=other, **dict(DEFAULT_CONTEST_DATA, password=None))
        self.assertFailed(self.check(own), "Rank id does not exist")
