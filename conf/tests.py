import hashlib
import os
import tempfile
import time
from unittest import mock

from django.conf import settings
from django.utils import timezone

from account.models import AdminType
from options.options import SysOptions
from utils.api.tests import APITestCase
from .models import JudgeServer


class SMTPConfigTest(APITestCase):
    def setUp(self):
        self.user = self.create_super_admin()
        self.url = self.reverse("smtp_admin_api")
        self.password = "testtest"

    def test_create_smtp_config(self):
        data = {"server": "smtp.test.com", "email": "test@test.com", "port": 465,
                "tls": True, "password": self.password}
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)
        self.assertTrue("password" not in resp.data)
        return resp

    def test_edit_without_password(self):
        self.test_create_smtp_config()
        data = {"server": "smtp1.test.com", "email": "test2@test.com", "port": 465,
                "tls": True}
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

    def test_edit_without_password1(self):
        self.test_create_smtp_config()
        data = {"server": "smtp.test.com", "email": "test@test.com", "port": 465,
                "tls": True, "password": ""}
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)
        self.assertEqual(SysOptions.smtp_config["password"], self.password)

    def test_edit_with_password(self):
        self.test_create_smtp_config()
        data = {"server": "smtp1.test.com", "email": "test2@test.com", "port": 465,
                "tls": True, "password": "newpassword"}
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

    @mock.patch("conf.views.send_email")
    def test_test_smtp(self, mocked_send_email):
        url = self.reverse("smtp_test_api")
        self.test_create_smtp_config()
        resp = self.client.post(url, data={"email": "test@test.com"})
        self.assertSuccess(resp)
        mocked_send_email.assert_called_once()


class WebsiteConfigAPITest(APITestCase):
    def test_create_website_config(self):
        self.create_super_admin()
        url = self.reverse("website_config_api")
        data = {"website_base_url": "http://test.com", "website_name": "test name",
                "website_name_shortcut": "test oj", "website_footer": "<a>test</a>",
                "allow_register": True, "submission_list_show_all": False}
        resp = self.client.post(url, data=data)
        self.assertSuccess(resp)

    def test_edit_website_config(self):
        self.create_super_admin()
        url = self.reverse("website_config_api")
        data = {"website_base_url": "http://test.com", "website_name": "test name",
                "website_name_shortcut": "test oj", "website_footer": "<img onerror=alert(1) src=#>",
                "allow_register": True, "submission_list_show_all": False}
        resp = self.client.post(url, data=data)
        self.assertSuccess(resp)
        self.assertEqual(SysOptions.website_footer, '<img src="#" />')

    def test_get_website_config(self):
        # do not need to login
        url = self.reverse("website_info_api")
        resp = self.client.get(url)
        self.assertSuccess(resp)


class JudgeServerHeartbeatTest(APITestCase):
    def setUp(self):
        self.url = self.reverse("judge_server_heartbeat_api")
        self.data = {"hostname": "testhostname", "judger_version": "1.0.4", "cpu_core": 4,
                     "cpu": 90.5, "memory": 80.3, "action": "heartbeat", "service_url": "http://127.0.0.1"}
        self.token = "test"
        self.hashed_token = hashlib.sha256(self.token.encode("utf-8")).hexdigest()
        SysOptions.judge_server_token = self.token
        self.headers = {"HTTP_X_JUDGE_SERVER_TOKEN": self.hashed_token, settings.IP_HEADER: "1.2.3.4"}

    def test_new_heartbeat(self):
        resp = self.client.post(self.url, data=self.data, **self.headers)
        self.assertSuccess(resp)
        server = JudgeServer.objects.first()
        self.assertEqual(server.ip, "127.0.0.1")

    def test_update_heartbeat(self):
        self.test_new_heartbeat()
        data = self.data
        data["judger_version"] = "2.0.0"
        data["cpu"] = 10
        resp = self.client.post(self.url, data=data, **self.headers)
        self.assertSuccess(resp)
        self.assertEqual(JudgeServer.objects.get(hostname=self.data["hostname"]).judger_version, data["judger_version"])
        self.assertEqual(JudgeServer.objects.get(hostname=self.data["hostname"]).cpu_usage, 10)


class JudgeServerAPITest(APITestCase):
    def setUp(self):
        self.server = JudgeServer.objects.create(**{"hostname": "testhostname", "judger_version": "1.0.4",
                                                    "cpu_core": 4, "cpu_usage": 90.5, "memory_usage": 80.3,
                                                    "last_heartbeat": timezone.now()})
        self.url = self.reverse("judge_server_api")
        self.create_super_admin()

    def test_get_judge_server(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]["servers"]), 1)

    def test_delete_judge_server(self):
        resp = self.client.delete(self.url + "?hostname=testhostname")
        self.assertSuccess(resp)
        self.assertFalse(JudgeServer.objects.filter(hostname="testhostname").exists())

    def test_disabled_judge_server(self):
        resp = self.client.put(self.url, data={"is_disabled": True, "id": self.server.id})
        self.assertSuccess(resp)
        self.assertTrue(JudgeServer.objects.get(id=self.server.id).is_disabled)


class LanguageListAPITest(APITestCase):
    def test_get_languages(self):
        resp = self.client.get(self.reverse("language_list_api"))
        self.assertSuccess(resp)


class TestCasePruneAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("prune_test_case_api")
        self.create_super_admin()

    def test_get_isolated_test_case(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)

    @mock.patch("conf.views.TestCasePruneAPI.delete_one")
    @mock.patch("conf.views.os.listdir")
    @mock.patch("conf.views.Problem")
    def test_delete_test_case(self, mocked_problem, mocked_listdir, mocked_delete_one):
        valid_id = "1172980672983b2b49820be3a741b109"
        mocked_problem.return_value = [valid_id, ]
        mocked_listdir.return_value = [valid_id, ".test", "aaa"]
        resp = self.client.delete(self.url)
        self.assertSuccess(resp)
        mocked_delete_one.assert_called_once_with(valid_id)

    def test_new_test_cases_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp, self.settings(TEST_CASE_DIR=tmp):
            for name, age in (("a" * 32, 25), ("b" * 32, 1)):
                os.mkdir(os.path.join(tmp, name))
                changed = time.time() - age * 3600
                os.utime(os.path.join(tmp, name), (changed, changed))
            self.assertSuccess(self.client.delete(self.url))
            self.assertEqual(os.listdir(tmp), ["b" * 32])

    @mock.patch("conf.views.TestCasePruneAPI.delete_one")
    def test_delete_only_test_cases(self, mocked_delete_one):
        self.assertFailed(self.client.delete(self.url + "?id=../public"), "Invalid id")
        mocked_delete_one.assert_not_called()


class CommitLogAPITest(APITestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.delete("commit_log:branches")
        cache.delete("commit_log:commits:backend")
        self.url = self.reverse("commit_log_api")
        self.create_super_admin()
        self.branches_payload = [{"name": "backend"}, {"name": "master"}]
        self.commits_payload = [{
            "sha": "abcdef1234567890abcdef",
            "html_url": "https://github.com/mysh212/ParallelJudgeServer/commit/abcdef1",
            "commit": {
                "message": "Fix dashboard test\n\nsome body text",
                "author": {"name": "ysh", "date": "2027-01-02T03:28:49Z"}
            },
            "author": {"login": "ysh", "avatar_url": "https://example.com/a.png"}
        }]

    def test_list_branches(self):
        with mock.patch("conf.views.requests.get") as mocked_get:
            mocked_get.return_value.status_code = 200
            mocked_get.return_value.json.return_value = self.branches_payload
            resp = self.client.get(self.url)
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["branches"], ["backend", "master"])
        self.assertEqual(resp.data["data"]["default_branch"], "master")

    def test_list_commits(self):
        with mock.patch("conf.views.requests.get") as mocked_get:
            mocked_get.return_value.status_code = 200
            # branch validation fetches the branch list first, then the commits
            mocked_get.return_value.json.side_effect = [self.branches_payload, self.commits_payload]
            resp = self.client.get(self.url, {"branch": "backend"})
        self.assertSuccess(resp)
        commit = resp.data["data"]["commits"][0]
        self.assertEqual(commit["short_sha"], "abcdef1")
        self.assertEqual(commit["title"], "Fix dashboard test")
        self.assertEqual(commit["author"], "ysh")
        self.assertEqual(commit["date"], "2027-01-02T03:28:49Z")

    def test_unknown_branch(self):
        with mock.patch("conf.views.requests.get") as mocked_get:
            mocked_get.return_value.status_code = 200
            mocked_get.return_value.json.return_value = self.branches_payload
            resp = self.client.get(self.url, {"branch": "nope"})
        self.assertFailed(resp, "Branch does not exist")

    def test_github_failure(self):
        import requests
        with mock.patch("conf.views.requests.get", side_effect=requests.RequestException("boom")):
            resp = self.client.get(self.url)
        self.assertFailed(resp, "Failed to fetch commit log from GitHub")


class DashboardInfoAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("dashboard_info_api")
        # dashboard statistics are restricted to Staff and Super Admin
        self.create_user("staff", "staff123", admin_type=AdminType.STAFF)

    def test_get_info(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["user_count"], 1)

    def test_regular_admin_is_denied(self):
        # create_admin logs in as a regular Admin, which is below Staff
        self.create_admin()
        resp = self.client.get(self.url)
        self.assertFailed(resp, "Please login first")


class OIDCConfigAPITest(APITestCase):
    def setUp(self):
        self.create_super_admin()
        self.url = self.reverse("oidc_config_api")
        self.config = {
            "enabled": True,
            "client_id": "oj-client",
            "client_secret": "oj-secret",
            "issuer": "",
            "authorization_endpoint": "https://sso.test/authorize",
            "token_endpoint": "https://sso.test/token",
            "userinfo_endpoint": "https://sso.test/userinfo",
            "jwks_uri": "",
            "scope": "openid profile email",
            "subject_claim": "sub",
            "username_claim": "preferred_username",
            "email_claim": "email",
            "unknown_user_action": "auto_create",
        }

    def tearDown(self):
        SysOptions.oidc_config = {}

    def test_save_and_get_config(self):
        resp = self.client.post(self.url, data=self.config)
        self.assertSuccess(resp)
        data = self.client.get(self.url).data["data"]
        self.assertEqual(data["client_id"], "oj-client")
        self.assertEqual(data["client_secret"], "")
        self.assertTrue(data["client_secret_set"])
        self.assertEqual(data["unknown_user_action"], "auto_create")
        self.assertTrue(self.client.get(self.reverse("website_info_api")).data["data"]["oidc_enabled"])

    def test_keep_secret_when_blank(self):
        self.assertSuccess(self.client.post(self.url, data=self.config))
        data = dict(self.config, client_secret="")
        self.assertSuccess(self.client.post(self.url, data=data))
        self.assertEqual(SysOptions.oidc_config["client_secret"], "oj-secret")

    def test_enabled_requires_endpoints(self):
        data = dict(self.config, authorization_endpoint="", token_endpoint="", userinfo_endpoint="")
        self.assertFailed(self.client.post(self.url, data=data))

    def test_insecure_endpoint_rejected(self):
        data = dict(self.config, token_endpoint="http://sso.test/token")
        self.assertFailed(self.client.post(self.url, data=data))

    def test_enabled_requires_client_credentials(self):
        data = dict(self.config, client_id="", client_secret="")
        self.assertFailed(self.client.post(self.url, data=data))

    @mock.patch("account.oidc.requests.get")
    def test_discover(self, mocked_get):
        response = mock.Mock()
        response.json.return_value = {
            "issuer": "https://sso.test",
            "authorization_endpoint": "https://sso.test/authorize",
            "token_endpoint": "https://sso.test/token",
            "userinfo_endpoint": "https://sso.test/userinfo",
            "jwks_uri": "https://sso.test/jwks",
        }
        mocked_get.return_value = response
        resp = self.client.post(self.reverse("oidc_discover_api"), data={"issuer": "https://sso.test"})
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["jwks_uri"], "https://sso.test/jwks")
