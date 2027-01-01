import os
import tempfile
import time

from io import BytesIO
from unittest import mock
from datetime import timedelta
from copy import deepcopy

from django.conf import settings
from django.contrib import auth
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.timezone import now
from otpauth import OtpAuth
from PIL import Image

from utils.api.tests import APIClient, APITestCase
from utils.cache import cache
from utils.shortcuts import rand_str
from options.options import SysOptions

from contest.models import Contest
from problem.models import Problem
from .models import AdminType, ProblemPermission, User, UserProfile
from utils.constants import ContestRuleType


class PermissionDecoratorTest(APITestCase):
    def setUp(self):
        self.regular_user = User.objects.create(username="regular_user")
        self.admin = User.objects.create(username="admin")
        self.super_admin = User.objects.create(username="super_admin")
        self.request = mock.MagicMock()
        self.request.user.is_authenticated = mock.MagicMock()

    def test_login_required(self):
        self.request.user.is_authenticated.return_value = False

    def test_admin_required(self):
        pass

    def test_super_admin_required(self):
        pass


class DuplicateUserCheckAPITest(APITestCase):
    def setUp(self):
        user = self.create_user("test", "test123", login=False)
        user.email = "test@test.com"
        user.save()
        self.url = self.reverse("check_username_or_email")

    def test_duplicate_username(self):
        resp = self.client.post(self.url, data={"username": "test"})
        data = resp.data["data"]
        self.assertEqual(data["username"], True)
        resp = self.client.post(self.url, data={"username": "Test"})
        self.assertEqual(resp.data["data"]["username"], True)

    def test_ok_username(self):
        resp = self.client.post(self.url, data={"username": "test1"})
        data = resp.data["data"]
        self.assertFalse(data["username"])

    def test_duplicate_email(self):
        resp = self.client.post(self.url, data={"email": "test@test.com"})
        self.assertEqual(resp.data["data"]["email"], True)
        resp = self.client.post(self.url, data={"email": "Test@Test.com"})
        self.assertTrue(resp.data["data"]["email"])

    def test_ok_email(self):
        resp = self.client.post(self.url, data={"email": "aa@test.com"})
        self.assertFalse(resp.data["data"]["email"])


class TFARequiredCheckAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("tfa_required_check")
        self.create_user("test", "test123", login=False)

    def test_not_required_tfa(self):
        resp = self.client.post(self.url, data={"username": "test"})
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["result"], False)

    def test_required_tfa(self):
        user = User.objects.first()
        user.two_factor_auth = True
        user.save()
        resp = self.client.post(self.url, data={"username": "test"})
        self.assertEqual(resp.data["data"]["result"], True)


class UserLoginAPITest(APITestCase):
    def setUp(self):
        self.username = self.password = "test"
        self.user = self.create_user(username=self.username, password=self.password, login=False)
        self.login_url = self.reverse("user_login_api")

    def _set_tfa(self):
        self.user.two_factor_auth = True
        tfa_token = rand_str(32)
        self.user.tfa_token = tfa_token
        self.user.save()
        return tfa_token

    def test_login_with_correct_info(self):
        response = self.client.post(self.login_url,
                                    data={"username": self.username, "password": self.password})
        self.assertDictEqual(response.data, {"error": None, "data": "Succeeded"})

        user = auth.get_user(self.client)
        self.assertTrue(user.is_authenticated)

    def test_login_with_correct_info_upper_username(self):
        resp = self.client.post(self.login_url, data={"username": self.username.upper(), "password": self.password})
        self.assertDictEqual(resp.data, {"error": None, "data": "Succeeded"})
        user = auth.get_user(self.client)
        self.assertTrue(user.is_authenticated)

    def test_login_with_wrong_info(self):
        response = self.client.post(self.login_url,
                                    data={"username": self.username, "password": "invalid_password"})
        self.assertDictEqual(response.data, {"error": "error", "data": "Invalid username or password"})

        user = auth.get_user(self.client)
        self.assertFalse(user.is_authenticated)

    def test_tfa_login(self):
        token = self._set_tfa()
        code = OtpAuth(token).totp()
        if len(str(code)) < 6:
            code = (6 - len(str(code))) * "0" + str(code)
        response = self.client.post(self.login_url,
                                    data={"username": self.username,
                                          "password": self.password,
                                          "tfa_code": code})
        self.assertDictEqual(response.data, {"error": None, "data": "Succeeded"})

        user = auth.get_user(self.client)
        self.assertTrue(user.is_authenticated)

    def test_tfa_login_wrong_code(self):
        self._set_tfa()
        response = self.client.post(self.login_url,
                                    data={"username": self.username,
                                          "password": self.password,
                                          "tfa_code": "qqqqqq"})
        self.assertDictEqual(response.data, {"error": "error", "data": "Invalid two factor verification code"})

        user = auth.get_user(self.client)
        self.assertFalse(user.is_authenticated)

    def test_tfa_login_without_code(self):
        self._set_tfa()
        response = self.client.post(self.login_url,
                                    data={"username": self.username,
                                          "password": self.password})
        self.assertDictEqual(response.data, {"error": "error", "data": "tfa_required"})

        user = auth.get_user(self.client)
        self.assertFalse(user.is_authenticated)

    def test_user_disabled(self):
        self.user.is_disabled = True
        self.user.save()
        resp = self.client.post(self.login_url, data={"username": self.username,
                                                      "password": self.password})
        self.assertDictEqual(resp.data, {"error": "error", "data": "Your account has been disabled"})


class CaptchaTest(APITestCase):
    def _set_captcha(self, session):
        captcha = rand_str(4)
        session["_django_captcha_key"] = captcha
        session["_django_captcha_expires_time"] = int(time.time()) + 30
        session.save()
        return captcha


class UserRegisterAPITest(CaptchaTest):
    def setUp(self):
        self.client = APIClient()
        self.register_url = self.reverse("user_register_api")
        self.captcha = rand_str(4)

        self.data = {"username": "test_user", "password": "testuserpassword",
                     "real_name": "real_name", "email": "test@qduoj.com",
                     "captcha": self._set_captcha(self.client.session)}

    def test_website_config_limit(self):
        SysOptions.allow_register = False
        resp = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "Register function has been disabled by admin"})

    def test_invalid_captcha(self):
        self.data["captcha"] = "****"
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": "error", "data": "Invalid captcha"})

        self.data.pop("captcha")
        response = self.client.post(self.register_url, data=self.data)
        self.assertTrue(response.data["error"] is not None)

    def test_register_with_correct_info(self):
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": None, "data": "Succeeded"})

    def test_username_already_exists(self):
        self.test_register_with_correct_info()

        self.data["captcha"] = self._set_captcha(self.client.session)
        self.data["email"] = "test1@qduoj.com"
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": "error", "data": "Username already exists"})

    def test_email_already_exists(self):
        self.test_register_with_correct_info()

        self.data["captcha"] = self._set_captcha(self.client.session)
        self.data["username"] = "test_user1"
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": "error", "data": "Email already exists"})


class SessionManagementAPITest(APITestCase):
    def setUp(self):
        self.create_user("test", "test123")
        self.url = self.reverse("session_management_api")
        # launch a request to provide session data
        login_url = self.reverse("user_login_api")
        self.client.post(login_url, data={"username": "test", "password": "test123"})

    def test_get_sessions(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)
        data = resp.data["data"]
        self.assertEqual(len(data), 1)

    # def test_delete_session_key(self):
    #     resp = self.client.delete(self.url + "?session_key=" + self.session_key)
    #     self.assertSuccess(resp)

    def test_delete_session_with_invalid_key(self):
        resp = self.client.delete(self.url + "?session_key=aaaaaaaaaa")
        self.assertDictEqual(resp.data, {"error": "error", "data": "Invalid session_key"})


class UserProfileAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("user_profile_api")

    def test_get_profile_without_login(self):
        resp = self.client.get(self.url)
        self.assertDictEqual(resp.data, {"error": None, "data": None})

    def test_get_profile(self):
        self.create_user("test", "test123")
        resp = self.client.get(self.url)
        self.assertSuccess(resp)

    def test_update_profile(self):
        self.create_user("test", "test123")
        update_data = {"real_name": "zemal", "submission_number": 233, "language": "en-US"}
        resp = self.client.put(self.url, data=update_data)
        self.assertSuccess(resp)
        data = resp.data["data"]
        self.assertEqual(data["real_name"], "zemal")
        self.assertEqual(data["submission_number"], 0)
        self.assertEqual(data["language"], "en-US")


class TwoFactorAuthAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("two_factor_auth_api")
        self.create_user("test", "test123")

    def _get_tfa_code(self):
        user = User.objects.first()
        code = OtpAuth(user.tfa_token).totp()
        if len(str(code)) < 6:
            code = (6 - len(str(code))) * "0" + str(code)
        return code

    def test_get_image(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)

    def test_open_tfa_with_invalid_code(self):
        self.test_get_image()
        resp = self.client.post(self.url, data={"code": "000000"})
        self.assertDictEqual(resp.data, {"error": "error", "data": "Invalid code"})

    def test_open_tfa_with_correct_code(self):
        self.test_get_image()
        code = self._get_tfa_code()
        resp = self.client.post(self.url, data={"code": code})
        self.assertSuccess(resp)
        user = User.objects.first()
        self.assertEqual(user.two_factor_auth, True)

    def test_close_tfa_with_invalid_code(self):
        self.test_open_tfa_with_correct_code()
        resp = self.client.post(self.url, data={"code": "000000"})
        self.assertDictEqual(resp.data, {"error": "error", "data": "Invalid code"})

    def test_close_tfa_with_correct_code(self):
        self.test_open_tfa_with_correct_code()
        code = self._get_tfa_code()
        resp = self.client.put(self.url, data={"code": code})
        self.assertSuccess(resp)
        user = User.objects.first()
        self.assertEqual(user.two_factor_auth, False)


@mock.patch("account.views.oj.send_email_async.send")
class ApplyResetPasswordAPITest(CaptchaTest):
    def setUp(self):
        self.create_user("test", "test123", login=False)
        user = User.objects.first()
        user.email = "test@oj.com"
        user.save()
        self.url = self.reverse("apply_reset_password_api")
        self.data = {"email": "test@oj.com", "captcha": self._set_captcha(self.client.session)}

    def _refresh_captcha(self):
        self.data["captcha"] = self._set_captcha(self.client.session)

    def test_apply_reset_password(self, send_email_send):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        send_email_send.assert_called()

    def test_shared_email(self, send_email_send):
        # users can be imported with the same address
        User.objects.create(username="other", email="Test@oj.com")
        resp = self.client.post(self.url, data=self.data)
        self.assertFailed(resp, "Several users have this email, please ask the administrator")
        send_email_send.assert_not_called()

    def test_apply_reset_password_twice_in_20_mins(self, send_email_send):
        self.test_apply_reset_password()
        send_email_send.reset_mock()
        self._refresh_captcha()
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "You can only reset password once per 20 minutes"})
        send_email_send.assert_not_called()

    def test_apply_reset_password_again_after_20_mins(self, send_email_send):
        self.test_apply_reset_password()
        user = User.objects.first()
        user.reset_password_token_expire_time = now() - timedelta(minutes=21)
        user.save()
        self._refresh_captcha()
        self.test_apply_reset_password()


class ResetPasswordAPITest(CaptchaTest):
    def setUp(self):
        self.create_user("test", "test123", login=False)
        self.url = self.reverse("reset_password_api")
        user = User.objects.first()
        user.reset_password_token = "online_judge?"
        user.reset_password_token_expire_time = now() + timedelta(minutes=20)
        user.save()
        self.data = {"token": user.reset_password_token,
                     "captcha": self._set_captcha(self.client.session),
                     "password": "test456"}

    def test_reset_password_with_correct_token(self):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        self.assertTrue(self.client.login(username="test", password="test456"))

    def test_reset_password_with_invalid_token(self):
        self.data["token"] = "aaaaaaaaaaa"
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "Token does not exist"})

    def test_reset_password_with_expired_token(self):
        user = User.objects.first()
        user.reset_password_token_expire_time = now() - timedelta(seconds=30)
        user.save()
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "Token has expired"})


class UserChangeEmailAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("user_change_email_api")
        self.user = self.create_user("test", "test123")
        self.new_mail = "test@oj.com"
        self.data = {"password": "test123", "new_email": self.new_mail}

    def test_change_email_success(self):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)

    def test_wrong_password(self):
        self.data["password"] = "aaaa"
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "Wrong password"})

    def test_duplicate_email(self):
        u = self.create_user("aa", "bb", login=False)
        u.email = self.new_mail
        u.save()
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "The email is owned by other account"})


class SessionRecordMiddlewareTest(APITestCase):
    def process_request(self, request):
        from account.middleware import SessionRecordMiddleware

        request.user = User.objects.create(username="iptest")
        request.session = self.client.session
        request.session.save()
        SessionRecordMiddleware(lambda req: None).process_request(request)
        return request

    def test_uses_x_forwarded_for_rightmost_value(self):
        from django.test import RequestFactory, override_settings

        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="203.0.113.1, 10.0.0.2")
        with override_settings(IP_HEADER="HTTP_X_FORWARDED_FOR"):
            request = self.process_request(request)

        self.assertEqual(request.ip, "10.0.0.2")

    def test_falls_back_to_x_real_ip(self):
        from django.test import RequestFactory, override_settings

        request = RequestFactory().get("/", HTTP_X_REAL_IP="203.0.113.8, 10.0.0.9")
        with override_settings(IP_HEADER="HTTP_X_FORWARDED_FOR"):
            request = self.process_request(request)

        self.assertEqual(request.ip, "10.0.0.9")

    def test_falls_back_to_remote_addr(self):
        from django.test import RequestFactory, override_settings

        request = RequestFactory().get("/")
        with override_settings(IP_HEADER="HTTP_X_FORWARDED_FOR"):
            request = self.process_request(request)

        self.assertEqual(request.ip, "127.0.0.1")


class StaffRoleTest(APITestCase):
    def setUp(self):
        self.staff = self.create_user("staff", "staff123", admin_type=AdminType.STAFF,
                                      problem_permission=ProblemPermission.ALL)
        self.root = self.create_user("root", "root123", admin_type=AdminType.SUPER_ADMIN,
                                     problem_permission=ProblemPermission.ALL, login=False)
        self.regular = self.create_user("regular", "reg123", login=False)

    def test_role_flags(self):
        self.assertTrue(self.staff.is_admin_role())
        self.assertTrue(self.staff.is_staff_role())
        self.assertFalse(self.staff.is_super_admin())
        self.assertTrue(self.staff.can_mgmt_all_problem())
        contest = Contest.objects.create(title="c", description="d", real_time_rank=False, rule_type="ACM",
                                         created_by=self.root, start_time=now(), end_time=now() + timedelta(hours=1))
        self.assertTrue(self.staff.is_contest_admin(contest))
        self.assertEqual(self.staff.problem_permission, ProblemPermission.ALL)

    def test_can_edit_users_but_not_super_admin(self):
        user_api = self.reverse("user_admin_api")
        data = {
            "id": self.regular.id,
            "username": "regular",
            "real_name": "",
            "email": None,
            "admin_type": AdminType.STAFF,
            "problem_permission": ProblemPermission.ALL,
            "open_api": False,
            "two_factor_auth": False,
            "is_disabled": False
        }
        resp = self.client.put(user_api, data=data)
        self.assertSuccess(resp)
        self.assertEqual(User.objects.get(id=self.regular.id).admin_type, AdminType.STAFF)
        self.assertEqual(User.objects.get(id=self.regular.id).problem_permission, ProblemPermission.ALL)

        resp = self.client.put(user_api, data=dict(data, admin_type=AdminType.SUPER_ADMIN))
        self.assertFailed(resp, "Permission denied")

        root_data = dict(data, id=self.root.id, username="root")
        resp = self.client.put(user_api, data=root_data)
        self.assertFailed(resp, "Permission denied")

    def test_can_manage_announcements(self):
        resp = self.client.post(self.reverse("announcement_admin_api"),
                                {"title": "hi", "content": "hello", "visible": True})
        self.assertSuccess(resp)

    def test_cannot_access_system_config_or_audit_log(self):
        resp = self.client.get(self.reverse("user_activity_log_api"))
        self.assertFailed(resp, "Please login first")
        resp = self.client.post(self.reverse("website_config_api"), {"website_name": "x"})
        self.assertFailed(resp, "Please login first")

    def test_can_access_dashboard_summary(self):
        # aggregate dashboard stats stay available to every admin role via /api/admin middleware
        resp = self.client.get(self.reverse("dashboard_info_api"))
        self.assertSuccess(resp)

    def test_can_list_all_contests(self):
        admin = self.create_user("admin", "admin123", admin_type=AdminType.ADMIN,
                                 problem_permission=ProblemPermission.OWN, login=False)
        Contest.objects.create(title="other contest", description="d", real_time_rank=False, rule_type="ACM",
                               created_by=admin, start_time=now(), end_time=now() + timedelta(hours=1))
        resp = self.client.get(self.reverse("contest_admin_api"))
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]["results"]), 1)


class UserChangePasswordAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("user_change_password_api")

        # Create user at first
        self.username = "test_user"
        self.old_password = "testuserpassword"
        self.new_password = "new_password"
        self.user = self.create_user(username=self.username, password=self.old_password, login=False)

        self.data = {"old_password": self.old_password, "new_password": self.new_password}

    def _get_tfa_code(self):
        user = User.objects.first()
        code = OtpAuth(user.tfa_token).totp()
        if len(str(code)) < 6:
            code = (6 - len(str(code))) * "0" + str(code)
        return code

    def test_login_required(self):
        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.data, {"error": "permission-denied", "data": "Please login first"})

    def test_valid_ola_password(self):
        self.assertTrue(self.client.login(username=self.username, password=self.old_password))
        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.data, {"error": None, "data": "Succeeded"})
        self.assertTrue(self.client.login(username=self.username, password=self.new_password))

    def test_invalid_old_password(self):
        self.assertTrue(self.client.login(username=self.username, password=self.old_password))
        self.data["old_password"] = "invalid"
        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.data, {"error": "error", "data": "Invalid old password"})

    def test_tfa_code_required(self):
        self.user.two_factor_auth = True
        self.user.tfa_token = "tfa_token"
        self.user.save()
        self.assertTrue(self.client.login(username=self.username, password=self.old_password))
        self.data["tfa_code"] = rand_str(6)
        resp = self.client.post(self.url, data=self.data)
        self.assertEqual(resp.data, {"error": "error", "data": "Invalid two factor verification code"})

        self.data["tfa_code"] = self._get_tfa_code()
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)


class UserRankAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("user_rank_api")
        self.create_user("test1", "test123", login=False)
        self.create_user("test2", "test123", login=False)
        test1 = User.objects.get(username="test1")
        profile1 = test1.userprofile
        profile1.submission_number = 10
        profile1.accepted_number = 10
        profile1.total_score = 240
        profile1.save()

        test2 = User.objects.get(username="test2")
        profile2 = test2.userprofile
        profile2.submission_number = 15
        profile2.accepted_number = 10
        profile2.total_score = 700
        profile2.save()

    def test_get_acm_rank(self):
        resp = self.client.get(self.url, data={"rule": ContestRuleType.ACM})
        self.assertSuccess(resp)
        data = resp.data["data"]["results"]
        self.assertEqual(data[0]["user"]["username"], "test1")
        self.assertEqual(data[1]["user"]["username"], "test2")

    def test_get_oi_rank(self):
        resp = self.client.get(self.url, data={"rule": ContestRuleType.OI})
        self.assertSuccess(resp)
        data = resp.data["data"]["results"]
        self.assertEqual(data[0]["user"]["username"], "test2")
        self.assertEqual(data[1]["user"]["username"], "test1")

    def test_admin_role_filted(self):
        self.create_admin("admin", "admin123")
        admin = User.objects.get(username="admin")
        profile1 = admin.userprofile
        profile1.submission_number = 20
        profile1.accepted_number = 5
        profile1.total_score = 300
        profile1.save()
        resp = self.client.get(self.url, data={"rule": ContestRuleType.ACM})
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]), 2)

        resp = self.client.get(self.url, data={"rule": ContestRuleType.OI})
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]), 2)


class ProfileProblemDisplayIDRefreshAPITest(APITestCase):
    def test_refresh(self):
        user = self.create_user("test", "test123")
        data = dict(title="t", description="d", input_description="i", output_description="o", samples=[], test_case_id="a",
                    test_case_score=[], languages=["C"], template={}, created_by=user, time_limit=1, memory_limit=1)
        problems = [Problem.objects.create(_id=f"new{i}", rule_type="OI" if i == 2 else "ACM", visible=i != 0, **data)
                    for i in range(3)]
        first, second, third = [str(item.id) for item in problems]
        UserProfile.objects.filter(user=user).update(
            # not in the order of the database, and one problem was deleted
            acm_problems_status={"problems": {"0": {"_id": "deleted"}, second: {"_id": "old1"}, first: {"_id": "old0"}}},
            oi_problems_status={"problems": {third: {"_id": "old2"}}})
        self.assertSuccess(self.client.get(self.reverse("display_id_fresh")))
        profile = UserProfile.objects.get(user=user)
        self.assertEqual(profile.acm_problems_status["problems"],
                         {"0": {"_id": "deleted"}, first: {"_id": "new0"}, second: {"_id": "new1"}})
        self.assertEqual(profile.oi_problems_status["problems"], {third: {"_id": "new2"}})


class DisabledUserTest(APITestCase):
    def test_existing_session(self):
        user = self.create_admin()
        contest = Contest.objects.create(title="c", description="d", real_time_rank=True, rule_type="ACM", created_by=user,
                                         start_time=now(), end_time=now() + timedelta(hours=1))
        requests = [(self.reverse("contest_admin_api"), {}), (self.reverse("contest_problem_api"), {"contest_id": contest.id})]
        for url, data in requests:
            self.assertSuccess(self.client.get(url, data))
        User.objects.filter(id=user.id).update(is_disabled=True)
        for url, data in requests:
            self.assertFailed(self.client.get(url, data))

    def test_sso(self):
        user = self.create_user("test", "test123", login=False)
        User.objects.filter(id=user.id).update(auth_token="token")
        self.assertSuccess(self.client.post(self.reverse("sso_api"), {"token": "token"}))
        User.objects.filter(id=user.id).update(is_disabled=True)
        self.assertFailed(self.client.post(self.reverse("sso_api"), {"token": "token"}), "User does not exist")


class ParallelUpdateTest(APITestCase):
    def test_profile_does_not_overwrite_results(self):
        user = self.create_user("test", "test123")

        def judged(*args):
            UserProfile.objects.filter(user=user).update(accepted_number=5)
            return mock.DEFAULT

        with mock.patch("account.views.oj.setattr", side_effect=judged, wraps=setattr, create=True):
            self.assertSuccess(self.client.put(self.reverse("user_profile_api"), {"mood": "hi"}))
        profile = UserProfile.objects.get(user=user)
        self.assertEqual((profile.accepted_number, profile.mood), (5, "hi"))


class AdminUserTest(APITestCase):
    def setUp(self):
        self.user = self.create_super_admin(login=True)
        self.username = self.password = "test"
        self.regular_user = self.create_user(username=self.username, password=self.password, login=False)
        self.url = self.reverse("user_admin_api")
        self.data = {"id": self.regular_user.id, "username": self.username, "real_name": "test_name",
                     "email": "test@qq.com", "admin_type": AdminType.REGULAR_USER,
                     "problem_permission": ProblemPermission.OWN, "open_api": True,
                     "two_factor_auth": False, "is_disabled": False}

    def test_user_list(self):
        response = self.client.get(self.url)
        self.assertSuccess(response)

    def test_edit_user_successfully(self):
        response = self.client.put(self.url, data=self.data)
        self.assertSuccess(response)
        resp_data = response.data["data"]
        self.assertEqual(resp_data["username"], self.username)
        self.assertEqual(resp_data["email"], "test@qq.com")
        self.assertEqual(resp_data["open_api"], True)
        self.assertEqual(resp_data["two_factor_auth"], False)
        self.assertEqual(resp_data["is_disabled"], False)
        self.assertEqual(resp_data["problem_permission"], ProblemPermission.NONE)

        self.assertTrue(self.regular_user.check_password("test"))

    def test_edit_user_oidc_sub(self):
        resp = self.client.put(self.url, data=dict(self.data, oidc_sub="s-admin"))
        self.assertSuccess(resp)
        self.assertTrue(resp.data["data"]["is_oidc_bound"])
        self.assertEqual(User.objects.get(id=self.regular_user.id).oidc_sub, "s-admin")

        resp = self.client.put(self.url, data=dict(self.data, oidc_sub=""))
        self.assertSuccess(resp)
        self.assertFalse(resp.data["data"]["is_oidc_bound"])
        self.assertIsNone(User.objects.get(id=self.regular_user.id).oidc_sub)

    def test_edit_user_unlink_oidc_without_password(self):
        self.regular_user.set_unusable_password()
        self.regular_user.oidc_sub = "s-nopass"
        self.regular_user.save()
        resp = self.client.put(self.url, data=dict(self.data, oidc_sub=""))
        self.assertFailed(resp, "Please set a password before unlinking SSO")
        self.assertEqual(User.objects.get(id=self.regular_user.id).oidc_sub, "s-nopass")

        resp = self.client.put(self.url, data=dict(self.data, oidc_sub="", password="newpassword"))
        self.assertSuccess(resp)
        self.assertIsNone(User.objects.get(id=self.regular_user.id).oidc_sub)

    def test_edit_user_duplicate_oidc_sub(self):
        other = self.create_user("other", "password", login=False)
        other.oidc_sub = "s-taken"
        other.save()
        resp = self.client.put(self.url, data=dict(self.data, oidc_sub="s-taken"))
        self.assertFailed(resp, "SSO identity is already linked to another user")
        self.assertIsNone(User.objects.get(id=self.regular_user.id).oidc_sub)

    def test_edit_user_without_own_email(self):
        User.objects.create(username="other", email="Same@qq.com")
        for old, new, error in ((None, None, None), ("same@qq.com", "same@qq.com", None), (None, "same@qq.com", "Email already exists"),
                                (None, "no email", "Invalid email"), ("no email", "", None)):
            User.objects.filter(id=self.regular_user.id).update(email=old)
            resp = self.client.put(self.url, data=dict(self.data, email=new, is_disabled=True))
            self.assertEqual(resp.data["data"] if resp.data["error"] else None, error)
            self.assertEqual(User.objects.get(id=self.regular_user.id).email, old if error else new or None)

    def test_edit_user_password(self):
        data = self.data
        new_password = "testpassword"
        data["password"] = new_password
        response = self.client.put(self.url, data=data)
        self.assertSuccess(response)
        user = User.objects.get(id=self.regular_user.id)
        self.assertFalse(user.check_password(self.password))
        self.assertTrue(user.check_password(new_password))

    def test_edit_user_tfa(self):
        data = self.data
        self.assertIsNone(self.regular_user.tfa_token)
        data["two_factor_auth"] = True
        response = self.client.put(self.url, data=data)
        self.assertSuccess(response)
        resp_data = response.data["data"]
        # if `tfa_token` is None, a new value will be generated
        self.assertTrue(resp_data["two_factor_auth"])
        token = User.objects.get(id=self.regular_user.id).tfa_token
        self.assertIsNotNone(token)

        response = self.client.put(self.url, data=data)
        self.assertSuccess(response)
        resp_data = response.data["data"]
        # if `tfa_token` is not None, the value is not changed
        self.assertTrue(resp_data["two_factor_auth"])
        self.assertEqual(User.objects.get(id=self.regular_user.id).tfa_token, token)

    def test_edit_user_openapi(self):
        data = self.data
        self.assertIsNone(self.regular_user.open_api_appkey)
        data["open_api"] = True
        response = self.client.put(self.url, data=data)
        self.assertSuccess(response)
        resp_data = response.data["data"]
        # if `open_api_appkey` is None, a new value will be generated
        self.assertTrue(resp_data["open_api"])
        key = User.objects.get(id=self.regular_user.id).open_api_appkey
        self.assertIsNotNone(key)

        response = self.client.put(self.url, data=data)
        self.assertSuccess(response)
        resp_data = response.data["data"]
        # if `openapi_app_key` is not None, the value is not changed
        self.assertTrue(resp_data["open_api"])
        self.assertEqual(User.objects.get(id=self.regular_user.id).open_api_appkey, key)

    def test_import_users(self):
        data = {"users": [["user1", "pass1", "eami1@e.com", "user1"],
                          ["user2", "pass3", "eamil3@e.com", "user2"]]
                }
        resp = self.client.post(self.url, data)
        self.assertSuccess(resp)
        # successfully created 2 users
        self.assertEqual(User.objects.all().count(), 4)

    def test_import_duplicate_user(self):
        data = {"users": [["user1", "pass1", "eami1@e.com", "user1"],
                          ["user1", "pass1", "eami1@e.com", "user1"]]
                }
        resp = self.client.post(self.url, data)
        self.assertFailed(resp, "DETAIL:  Key (username)=(user1) already exists.")
        # no user is created
        self.assertEqual(User.objects.all().count(), 2)

    def test_names_that_only_differ_in_case(self):
        resp = self.client.post(self.url, {"users": [["TEST", "pass1", "a@e.com", "a"]]})
        self.assertFailed(resp, "DETAIL:  Key (username)=(test) already exists.")
        # older versions did not change the case
        user = self.create_user("Alice", "test123", login=False)
        resp = self.client.post(self.reverse("check_username_or_email"), {"username": "alice"})
        self.assertTrue(resp.data["data"]["username"])
        with mock.patch("account.views.oj.Captcha.check", return_value=True):
            resp = self.client.post(self.reverse("user_register_api"), {"username": "alice", "password": "test123",
                                                                        "email": "alice@e.com", "captcha": "a"})
        self.assertFailed(resp, "Username already exists")
        self.assertFailed(self.client.put(self.url, dict(self.data, username="alice")), "Username already exists")
        self.assertSuccess(self.client.put(self.url, dict(self.data, id=user.id, username="alice")))

    def test_delete_users(self):
        self.test_import_users()
        user_ids = User.objects.filter(username__in=["user1", "user2"]).values_list("id", flat=True)
        user_ids = ",".join([str(id) for id in user_ids])
        resp = self.client.delete(self.url + "?id=" + user_ids)
        self.assertSuccess(resp)
        self.assertEqual(User.objects.all().count(), 2)


class GenerateUserAPITest(APITestCase):
    def setUp(self):
        self.create_super_admin()
        self.url = self.reverse("generate_user_api")
        self.data = {
            "number_from": 100, "number_to": 105,
            "prefix": "pre", "suffix": "suf",
            "default_email": "test@test.com",
            "password_length": 8
        }

    def test_error_case(self):
        data = deepcopy(self.data)
        data["prefix"] = "t" * 16
        data["suffix"] = "s" * 14
        resp = self.client.post(self.url, data=data)
        self.assertEqual(resp.data["data"], "Username should not more than 32 characters")

        data2 = deepcopy(self.data)
        data2["number_from"] = 106
        resp = self.client.post(self.url, data=data2)
        self.assertEqual(resp.data["data"], "Start number must be lower than end number")

    @mock.patch("account.views.admin.xlsxwriter.Workbook")
    def test_generate_user_success(self, mock_workbook):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        mock_workbook.assert_called()


class OpenAPIAppkeyAPITest(APITestCase):
    def setUp(self):
        self.user = self.create_super_admin()
        self.url = self.reverse("open_api_appkey_api")

    def test_reset_appkey(self):
        resp = self.client.post(self.url, data={})
        self.assertFailed(resp)

        self.user.open_api = True
        self.user.save()
        resp = self.client.post(self.url, data={})
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["appkey"], User.objects.get(username=self.user.username).open_api_appkey)


class PrivacyAPITest(APITestCase):
    def setUp(self):
        self.user = self.create_user("alice", "test123", login=False)
        profile = self.user.userprofile
        profile.real_name = "secret name"
        profile.submission_number = 1
        profile.acm_problems_status = {"problems": {"1": {}}, "contest_problems": {"2": {}}}
        profile.oi_problems_status = {"contest_problems": {"2": {}}}
        profile.save()

    def assertHidden(self, resp, *keys):
        self.assertSuccess(resp)
        content = resp.content.decode()
        for key in keys:
            self.assertNotIn(key, content)

    def test_rank(self):
        self.assertHidden(self.client.get(self.reverse("user_rank_api")), "secret name", "problems", "email")

    def test_profile_of_others(self):
        self.create_user("bob", "test123")
        resp = self.client.get(self.reverse("user_profile_api"), {"username": "alice"})
        self.assertHidden(resp, "secret name", "contest_problems", "email", "last_login", "two_factor_auth")
        self.assertEqual(resp.data["data"]["acm_problems_status"], {"problems": {"1": {}}})

    def test_own_profile(self):
        self.client.login(username="alice", password="test123")
        resp = self.client.get(self.reverse("user_profile_api"))
        self.assertHidden(resp, "contest_problems")
        self.assertEqual(resp.data["data"]["real_name"], "secret name")
        self.assertIn("email", resp.data["data"]["user"])


class LoginLimitTest(APITestCase):
    def setUp(self):
        self.user = self.create_user("limited", "test123", login=False)
        self.url = self.reverse("user_login_api")

    def login(self, password, username="Limited", **kwargs):
        headers = {k: kwargs.pop(k) for k in list(kwargs) if k.startswith("HTTP_")}
        return self.client.post(self.url, data={"username": username, "password": password, **kwargs}, **headers)

    def assertLimited(self, **kwargs):
        for _ in range(10):
            self.assertEqual(self.login("wrong", **kwargs).data["data"], "Invalid username or password")
        self.assertIn("Too many", self.login("test123", **kwargs).data["data"])

    def test_limit(self):
        self.assertLimited()
        self.assertFalse(auth.get_user(self.client).is_authenticated)
        # other addresses are not affected
        self.assertSuccess(self.login("test123", **{settings.IP_HEADER: "192.0.2.1"}))

    def test_x_real_ip_fallback_is_independent(self):
        from django.test import override_settings

        with override_settings(IP_HEADER="HTTP_X_FORWARDED_FOR"):
            self.assertLimited()
            # the bundled nginx provides X-Real-IP when there is no XFF header
            self.assertSuccess(self.login("test123", HTTP_X_REAL_IP="198.51.100.9"))

    def test_logged_in_as_somebody_else(self):
        self.create_user("attacker", "test123")
        self.assertLimited()
        self.assertEqual(auth.get_user(self.client).username, "attacker")

    def test_with_appkey(self):
        attacker = self.create_user("attacker", "test123", login=False)
        attacker.open_api = True
        attacker.open_api_appkey = "key"
        attacker.save()
        self.assertLimited(HTTP_APPKEY="key")

    def test_success_of_another_account_does_not_reset_the_limit(self):
        self.create_user("attacker", "test123", login=False)
        for _ in range(10):
            self.login("wrong")
            self.assertSuccess(self.login("test123", username="attacker"))
        self.assertIn("Too many", self.login("test123").data["data"])

    def test_wrong_username(self):
        username = "nobody-" + rand_str(8)
        self.assertLimited(username=username)
        self.assertSuccess(self.login("test123"))

    def test_success_resets_the_limit(self):
        for _ in range(3):
            for _ in range(9):
                self.login("wrong")
            self.assertSuccess(self.login("test123"))
            self.client.logout()

    def test_tfa_code(self):
        token = rand_str()
        self.user.two_factor_auth = True
        self.user.tfa_token = token
        self.user.save()
        # the front end asks for the code after this, it is no failure
        for _ in range(20):
            self.assertEqual(self.login("test123").data["data"], "tfa_required")
        for _ in range(10):
            self.assertEqual(self.login("test123", tfa_code="qqqqqq").data["data"], "Invalid two factor verification code")
        code = "%06d" % OtpAuth(token).totp()
        self.assertIn("Too many", self.login("test123", tfa_code=code).data["data"])

    def test_limit_ends(self):
        self.login("wrong")
        self.assertIn(cache.ttl(f"login_failures:127.0.0.1:{self.user.id}"), range(1, 601))

    def test_addresses(self):
        # a client can choose the first items of X-Forwarded-For and all addresses of its own network
        header = settings.IP_HEADER
        for name in ("{}, 192.0.2.7", "2001:db8::{}"):
            with self.subTest(name=name):
                for i in range(10):
                    self.login("wrong", **{header: name.format(i)})
                self.assertIn("Too many", self.login("test123", **{header: name.format("a")}).data["data"])


class AvatarUploadAPITest(APITestCase):
    def upload(self, name, content):
        with tempfile.TemporaryDirectory() as tmp, self.settings(AVATAR_UPLOAD_DIR=tmp):
            resp = self.client.post(self.reverse("avatar_upload_api"), format="multipart",
                                    data={"image": SimpleUploadedFile(name, content)})
            return resp.data, os.listdir(tmp)

    def test_content(self):
        user = self.create_user("test", "test123")
        self.assertEqual(self.upload("a.png", b"<html><script>alert(1)</script>"),
                         ({"error": "error", "data": "Invalid file content"}, []))
        self.assertEqual(self.upload("a.svg", b"<svg/>")[1], [])
        content = BytesIO()
        Image.new("RGB", (4, 4)).save(content, "PNG")
        data, files = self.upload("a.jpg", content.getvalue())
        self.assertIsNone(data["error"])
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith(".png"))
        user.userprofile.refresh_from_db()
        self.assertTrue(user.userprofile.avatar.endswith(files[0]))


class OIDCLoginTest(APITestCase):
    def setUp(self):
        SysOptions.oidc_config = {
            "enabled": True,
            "client_id": "oj-client",
            "client_secret": "oj-secret",
            "authorization_endpoint": "https://sso.test/authorize",
            "token_endpoint": "https://sso.test/token",
            "userinfo_endpoint": "https://sso.test/userinfo",
            "subject_claim": "sub",
            "username_claim": "preferred_username",
            "email_claim": "email",
            "unknown_user_action": "reject",
        }
        self.login_url = self.reverse("oidc_login_api")
        self.callback_url = self.reverse("oidc_callback_api")

    def tearDown(self):
        SysOptions.oidc_config = {}

    def mock_idp(self, claims):
        token = mock.Mock()
        token.json.return_value = {"access_token": "access-token"}
        userinfo = mock.Mock()
        userinfo.json.return_value = claims
        return (mock.patch("account.oidc.requests.post", return_value=token),
                mock.patch("account.oidc.requests.get", return_value=userinfo))

    def start_login(self):
        resp = self.client.get(self.login_url)
        self.assertSuccess(resp)
        return resp.data["data"]["url"]

    def test_disabled(self):
        config = dict(SysOptions.oidc_config, enabled=False)
        SysOptions.oidc_config = config
        self.assertFailed(self.client.get(self.login_url), "OIDC login is not enabled")

    def test_authorization_url(self):
        from urllib.parse import parse_qs, urlsplit
        url = self.start_login()
        parts = urlsplit(url)
        params = parse_qs(parts.query)
        self.assertEqual(parts.netloc, "sso.test")
        self.assertEqual(params["client_id"], ["oj-client"])
        self.assertEqual(params["response_type"], ["code"])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(params["redirect_uri"], [SysOptions.website_base_url.rstrip("/") + "/api/oidc/callback/"])
        self.assertEqual(self.client.session["oidc_auth"]["state"], params["state"][0])

    def test_invalid_state(self):
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        resp = self.client.get(self.callback_url, data={"code": "code", "state": "wrong"})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("oidc_error=Invalid+OIDC+state", resp["Location"])
        # An unrelated bad callback must not cancel a login already in progress
        self.assertEqual(self.client.session["oidc_auth"]["state"], state)

    def test_state_is_single_use(self):
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "s1", "preferred_username": "alice"})
        with post_mock, get_mock:
            self.client.get(self.callback_url, data={"code": "code", "state": state})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertIn("oidc_error=Invalid+OIDC+state", resp["Location"])

    def test_login_bound_user(self):
        user = self.create_user("alice", "password", login=False)
        user.oidc_sub = "s1"
        user.save()
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        # The username claim is different: only the bound subject identifies the account
        post_mock, get_mock = self.mock_idp({"sub": "s1", "preferred_username": "somebody-else"})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp["Location"].endswith("?oidc_login=success"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)

    def test_unverified_username_cannot_take_over_account(self):
        admin = self.create_super_admin("root", "password", login=False)
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "attacker-sub", "preferred_username": "root",
                                             "email": "attacker@test.com"})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertIn("oidc_error=", resp["Location"])
        self.assertNotIn("_auth_user_id", self.client.session)
        admin.refresh_from_db()
        self.assertIsNone(admin.oidc_sub)

    def test_verified_email_links_unbound_account(self):
        user = self.create_user("alice", "password", login=False)
        user.email = "alice@test.com"
        user.save()
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "s1", "preferred_username": "somebody-else",
                                             "email": "alice@test.com", "email_verified": True})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertTrue(resp["Location"].endswith("?oidc_login=success"))
        user.refresh_from_db()
        self.assertEqual(user.oidc_sub, "s1")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)

    def test_unknown_user_rejected(self):
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "s1", "preferred_username": "nobody"})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertIn("oidc_error=", resp["Location"])
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unknown_user_auto_create(self):
        config = dict(SysOptions.oidc_config, unknown_user_action="auto_create")
        SysOptions.oidc_config = config
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "s1", "preferred_username": "New User!",
                                             "email": "new@test.com", "email_verified": True})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertTrue(resp["Location"].endswith("?oidc_login=success"))
        user = User.objects.get(username="new_user")
        self.assertEqual(user.email, "new@test.com")
        self.assertEqual(user.oidc_sub, "s1")
        self.assertFalse(user.has_usable_password())
        self.assertTrue(UserProfile.objects.filter(user=user).exists())

    def test_disabled_user_rejected(self):
        user = self.create_user("alice", "password", login=False)
        user.is_disabled = True
        user.oidc_sub = "s1"
        user.save()
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "s1", "preferred_username": "alice"})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertIn("oidc_error=", resp["Location"])
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_sso_created_user_sets_password_and_unlinks(self):
        config = dict(SysOptions.oidc_config, unknown_user_action="auto_create")
        SysOptions.oidc_config = config
        self.start_login()
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "s-new", "preferred_username": "ssouser"})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertTrue(resp["Location"].endswith("?oidc_login=success"))
        user = User.objects.get(username="ssouser")
        self.assertFalse(user.has_usable_password())

        # Cannot unlink without a password
        self.assertFailed(self.client.post(self.reverse("oidc_unlink_api"), data={"password": "anything"}),
                          "Please set a password before unlinking SSO")

        # Can set a password without an old password
        change_url = self.reverse("user_change_password_api")
        self.assertSuccess(self.client.post(change_url, data={"new_password": "newpassword"}))
        user.refresh_from_db()
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.check_password("newpassword"))

        # Changing the password invalidates the old session, so log in again with it
        self.assertTrue(self.client.login(username="ssouser", password="newpassword"))

        # Wrong password cannot unlink
        self.assertFailed(self.client.post(self.reverse("oidc_unlink_api"), data={"password": "wrong"}),
                          "Invalid password")
        self.assertSuccess(self.client.post(self.reverse("oidc_unlink_api"), data={"password": "newpassword"}))
        user.refresh_from_db()
        self.assertIsNone(user.oidc_sub)

    def test_id_token_issuer_trailing_slash(self):
        from account import oidc
        payload = {"iss": "https://sso.test/application/o/oj/", "aud": "oj-client",
                   "exp": 9999999999, "sub": "s1", "nonce": "n1"}
        endpoints = {"jwks_uri": "https://sso.test/application/o/oj/jwks/"}
        with mock.patch("jwt.get_unverified_header", return_value={"alg": "RS256"}), \
             mock.patch("jwt.decode", side_effect=[payload, payload]) as decode_mock, \
             mock.patch("account.oidc._get_signing_key", return_value="public-key"):
            claims = oidc._verify_id_token("id-token", SysOptions.oidc_config, endpoints,
                                           "n1", "https://sso.test/application/o/oj")
        self.assertEqual(claims["sub"], "s1")
        self.assertEqual(decode_mock.call_args.kwargs["issuer"], payload["iss"])

    def test_link_existing_account(self):
        self.create_user("alice", "password")
        SysOptions.oidc_config = dict(SysOptions.oidc_config, unknown_user_action="reject")
        url = self.client.get(self.login_url, data={"link": "1"})
        self.assertSuccess(url)
        state = self.client.session["oidc_auth"]["state"]
        self.assertEqual(str(self.client.session["oidc_auth"]["link_user_id"]), self.client.session["_auth_user_id"])
        post_mock, get_mock = self.mock_idp({"sub": "s-link", "preferred_username": "other"})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertTrue(resp["Location"].endswith("?oidc_login=linked"))
        user = User.objects.get(username="alice")
        self.assertEqual(user.oidc_sub, "s-link")

    def test_link_rejects_subject_already_bound(self):
        owner = self.create_user("owner", "password", login=False)
        owner.oidc_sub = "s-link"
        owner.save()
        self.create_user("alice", "password")
        self.client.get(self.login_url, data={"link": "1"})
        state = self.client.session["oidc_auth"]["state"]
        post_mock, get_mock = self.mock_idp({"sub": "s-link"})
        with post_mock, get_mock:
            resp = self.client.get(self.callback_url, data={"code": "code", "state": state})
        self.assertIn("oidc_error=", resp["Location"])
        self.assertIsNone(User.objects.get(username="alice").oidc_sub)

    def test_link_requires_logged_in_user(self):
        self.assertFailed(self.client.get(self.login_url, data={"link": "1"}), "Please login first")

    def test_id_token_rejects_other_issuer(self):
        from account import oidc
        payload = {"iss": "https://evil.test/application/o/oj/", "aud": "oj-client",
                   "exp": 9999999999, "sub": "s1", "nonce": "n1"}
        endpoints = {"jwks_uri": "https://sso.test/application/o/oj/jwks/"}
        with mock.patch("jwt.get_unverified_header", return_value={"alg": "RS256"}), \
             mock.patch("jwt.decode", return_value=payload), \
             mock.patch("account.oidc._get_signing_key", return_value="public-key"):
            with self.assertRaisesRegex(oidc.OIDCError, "issuer mismatch"):
                oidc._verify_id_token("id-token", SysOptions.oidc_config, endpoints,
                                      "n1", "https://sso.test/application/o/oj")

    def test_jwks_fetched_with_requests(self):
        from account import oidc
        response = mock.Mock()
        response.json.return_value = {"keys": [{"kty": "RSA", "kid": "k1"}]}
        jwk = mock.Mock(key_type="RSA", public_key_use="sig", key_id="k1", key="public-key")
        with mock.patch("account.oidc.requests.get", return_value=response) as get_mock, \
             mock.patch("jwt.PyJWKSet.from_dict", return_value=mock.Mock(keys=[jwk])):
            self.assertEqual(oidc._get_signing_key("https://sso.test/jwks", "k1"), "public-key")
        self.assertEqual(get_mock.call_args.kwargs["headers"]["User-Agent"], "OnlineJudge-OIDC/1.0")

    def test_jwks_ignores_symmetric_keys(self):
        from account import oidc
        jwk = mock.Mock(key_type="oct", public_key_use="sig", key_id="k1", key=b"secret")
        with mock.patch("account.oidc.requests.get", return_value=mock.Mock()), \
             mock.patch("jwt.PyJWKSet.from_dict", return_value=mock.Mock(keys=[jwk])):
            with self.assertRaisesRegex(oidc.OIDCError, "No matching OIDC signing key"):
                oidc._get_signing_key("https://sso.test/jwks", "k1")

    def test_id_token_requires_azp_for_multiple_audiences(self):
        from account import oidc
        payload = {"iss": "https://sso.test/application/o/oj", "aud": ["oj-client", "other-client"],
                   "exp": 9999999999, "sub": "s1", "nonce": "n1"}
        endpoints = {"jwks_uri": "https://sso.test/application/o/oj/jwks/"}
        with mock.patch("jwt.get_unverified_header", return_value={"alg": "RS256"}), \
             mock.patch("jwt.decode", return_value=payload), \
             mock.patch("account.oidc._get_signing_key", return_value="public-key"):
            with self.assertRaisesRegex(oidc.OIDCError, "authorized party mismatch"):
                oidc._verify_id_token("id-token", SysOptions.oidc_config, endpoints,
                                      "n1", "https://sso.test/application/o/oj")

    def test_userinfo_cannot_override_id_token_subject(self):
        from account import oidc
        endpoints = {"userinfo_endpoint": "https://sso.test/userinfo"}
        userinfo = mock.Mock()
        userinfo.json.return_value = {"sub": "attacker-sub"}
        with mock.patch("account.oidc.requests.get", return_value=userinfo), \
             mock.patch("account.oidc._verify_id_token", return_value={"sub": "real-sub"}):
            with self.assertRaisesRegex(oidc.OIDCError, "subject mismatch"):
                oidc.fetch_claims(SysOptions.oidc_config,
                                  {"access_token": "access", "id_token": "id"}, endpoints,
                                  "n1", "https://sso.test")

    def test_unlink_is_rate_limited(self):
        user = self.create_user("alice", "password")
        user.oidc_sub = "s-link"
        user.save()
        url = self.reverse("oidc_unlink_api")
        for _ in range(11):
            resp = self.client.post(url, data={"password": "wrong"})
        self.assertFailed(resp, "Too many failed attempts, please try again later")
        self.assertEqual(User.objects.get(id=user.id).oidc_sub, "s-link")
