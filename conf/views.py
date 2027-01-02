import hashlib
import os
import re
import shutil
import smtplib
import time
from datetime import datetime, timezone as dt_timezone

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from requests.exceptions import RequestException

from account import oidc
from account.log import log_user_activity
from account.decorators import super_admin_required, staff_role_required
from account.models import User
from contest.models import Contest
from judge.dispatcher import process_pending_task
from options.options import SysOptions
from problem.models import Problem
from submission.models import Submission
from utils.api import APIView, CSRFExemptAPIView, validate_serializer
from utils.shortcuts import send_email, get_env
from utils.xss_filter import XSSHtml
from .models import JudgeServer
from .serializers import (CreateEditWebsiteConfigSerializer,
                          CreateSMTPConfigSerializer, EditSMTPConfigSerializer,
                          JudgeServerHeartbeatSerializer,
                          JudgeServerSerializer, TestSMTPConfigSerializer, EditJudgeServerSerializer,
                          OIDCConfigSerializer, OIDCDiscoverSerializer)


class SMTPAPI(APIView):
    @super_admin_required
    def get(self, request):
        smtp = SysOptions.smtp_config
        if not smtp:
            return self.success(None)
        smtp.pop("password", None)
        return self.success(smtp)

    @super_admin_required
    @validate_serializer(CreateSMTPConfigSerializer)
    def post(self, request):
        SysOptions.smtp_config = request.data
        log_user_activity(request, "admin_update_smtp_config")
        return self.success()

    @super_admin_required
    @validate_serializer(EditSMTPConfigSerializer)
    def put(self, request):
        smtp = SysOptions.smtp_config
        data = request.data
        for item in ["server", "port", "email", "tls"]:
            smtp[item] = data[item]
        # the front end sends an empty one if it was not changed
        if data.get("password"):
            smtp["password"] = data["password"]
        SysOptions.smtp_config = smtp
        log_user_activity(request, "admin_update_smtp_config")
        return self.success()


class SMTPTestAPI(APIView):
    @super_admin_required
    @validate_serializer(TestSMTPConfigSerializer)
    def post(self, request):
        if not SysOptions.smtp_config:
            return self.error("Please setup SMTP config at first")
        try:
            send_email(smtp_config=SysOptions.smtp_config,
                       from_name=SysOptions.website_name_shortcut,
                       to_name=request.user.username,
                       to_email=request.data["email"],
                       subject="You have successfully configured SMTP",
                       content="You have successfully configured SMTP")
        except smtplib.SMTPResponseException as e:
            # guess error message encoding
            msg = b"Failed to send email"
            try:
                msg = e.smtp_error
                # qq mail
                msg = msg.decode("gbk")
            except Exception:
                msg = msg.decode("utf-8", "ignore")
            return self.error(msg)
        except Exception as e:
            msg = str(e)
            return self.error(msg)
        return self.success()


class WebsiteConfigAPI(APIView):
    def get(self, request):
        ret = {key: getattr(SysOptions, key) for key in
               ["website_base_url", "website_name", "website_name_shortcut",
                "website_footer", "allow_register", "submission_list_show_all"]}
        ret["oidc_enabled"] = oidc.is_enabled()
        return self.success(ret)

    @super_admin_required
    @validate_serializer(CreateEditWebsiteConfigSerializer)
    def post(self, request):
        for k, v in request.data.items():
            if k == "website_footer":
                with XSSHtml() as parser:
                    v = parser.clean(v)
            setattr(SysOptions, k, v)
        log_user_activity(request, "admin_update_website_config", detail={"keys": list(request.data.keys())})
        return self.success()


class OIDCConfigAPI(APIView):
    @super_admin_required
    def get(self, request):
        config = oidc.get_config()
        config["client_secret_set"] = bool(config["client_secret"])
        config["client_secret"] = ""
        config["redirect_uri"] = oidc.get_redirect_uri()
        return self.success(config)

    @super_admin_required
    @validate_serializer(OIDCConfigSerializer)
    def post(self, request):
        config = oidc.get_config()
        config.update(request.data)
        # An empty secret means "keep the existing one" when already configured
        if not config["client_secret"] and SysOptions.oidc_config.get("client_secret"):
            config["client_secret"] = SysOptions.oidc_config["client_secret"]
        try:
            endpoints = oidc.get_endpoints(config)
            for key in oidc.ENDPOINT_KEYS:
                if not config[key] and endpoints[key]:
                    config[key] = endpoints[key]
        except oidc.OIDCError as e:
            return self.error(str(e))
        if config["enabled"]:
            if not config["client_id"] or not config["client_secret"]:
                return self.error("Client ID and Client Secret are required")
            if not all(endpoints[key] for key in ("authorization_endpoint", "token_endpoint", "userinfo_endpoint")):
                return self.error("Please configure the OIDC endpoints or issuer")
        SysOptions.oidc_config = config
        log_user_activity(request, "admin_update_oidc_config")
        return self.success()

    put = post


class OIDCDiscoverAPI(APIView):
    @super_admin_required
    @validate_serializer(OIDCDiscoverSerializer)
    def post(self, request):
        try:
            document = oidc.discover(request.data["issuer"].strip())
        except oidc.OIDCError as e:
            return self.error(str(e))
        return self.success({key: document.get(key, "") for key in
                             ["issuer", "authorization_endpoint", "token_endpoint",
                              "userinfo_endpoint", "jwks_uri"]})


class JudgeServerAPI(APIView):
    @super_admin_required
    def get(self, request):
        servers = JudgeServer.objects.all().order_by("-last_heartbeat")
        return self.success({"token": SysOptions.judge_server_token,
                             "servers": JudgeServerSerializer(servers, many=True).data})

    @super_admin_required
    def delete(self, request):
        hostname = request.GET.get("hostname")
        if hostname:
            JudgeServer.objects.filter(hostname=hostname).delete()
        return self.success()

    @validate_serializer(EditJudgeServerSerializer)
    @super_admin_required
    def put(self, request):
        is_disabled = request.data.get("is_disabled", False)
        JudgeServer.objects.filter(id=request.data["id"]).update(is_disabled=is_disabled)
        if not is_disabled:
            process_pending_task()
        return self.success()


class JudgeServerHeartbeatAPI(CSRFExemptAPIView):
    @validate_serializer(JudgeServerHeartbeatSerializer)
    def post(self, request):
        data = request.data
        client_token = request.META.get("HTTP_X_JUDGE_SERVER_TOKEN")
        if hashlib.sha256(SysOptions.judge_server_token.encode("utf-8")).hexdigest() != client_token:
            return self.error("Invalid token")

        try:
            server = JudgeServer.objects.get(hostname=data["hostname"])
            server.judger_version = data["judger_version"]
            server.cpu_core = data["cpu_core"]
            server.memory_usage = data["memory"]
            server.cpu_usage = data["cpu"]
            server.service_url = data["service_url"]
            server.ip = request.ip
            server.last_heartbeat = timezone.now()
            server.save(update_fields=["judger_version", "cpu_core", "memory_usage", "cpu_usage", "service_url", "ip",
                                       "last_heartbeat"])
        except JudgeServer.DoesNotExist:
            JudgeServer.objects.create(hostname=data["hostname"],
                                       judger_version=data["judger_version"],
                                       cpu_core=data["cpu_core"],
                                       memory_usage=data["memory"],
                                       cpu_usage=data["cpu"],
                                       ip=request.META["REMOTE_ADDR"],
                                       service_url=data["service_url"],
                                       last_heartbeat=timezone.now(),
                                       )
        # 新server上线 处理队列中的，防止没有新的提交而导致一直waiting
        process_pending_task()

        return self.success()


class LanguagesAPI(APIView):
    def get(self, request):
        return self.success({"languages": SysOptions.languages, "spj_languages": SysOptions.spj_languages})


class TestCasePruneAPI(APIView):
    @super_admin_required
    def get(self, request):
        """
        return orphan test_case list
        """
        ret_data = []
        dir_to_be_removed = self.get_orphan_ids()

        # return an iterator
        for d in os.scandir(settings.TEST_CASE_DIR):
            if d.name in dir_to_be_removed:
                ret_data.append({"id": d.name, "create_time": d.stat().st_mtime})
        return self.success(ret_data)

    @super_admin_required
    def delete(self, request):
        test_case_id = request.GET.get("id")
        if test_case_id:
            if not re.match(r"^[a-zA-Z0-9]+\Z", test_case_id):
                return self.error("Invalid id")
            self.delete_one(test_case_id)
            log_user_activity(request, "admin_prune_test_case", target=test_case_id)
            return self.success()
        ids = list(self.get_orphan_ids())
        for i in ids:
            self.delete_one(i)
        log_user_activity(request, "admin_prune_test_case", detail={"count": len(ids)})
        return self.success()

    @staticmethod
    def get_orphan_ids():
        db_ids = Problem.objects.all().values_list("test_case_id", flat=True)
        disk_ids = os.listdir(settings.TEST_CASE_DIR)
        test_case_re = re.compile(r"^[a-zA-Z0-9]{32}$")
        disk_ids = filter(lambda f: test_case_re.match(f), disk_ids)
        return [id for id in set(disk_ids) - set(db_ids) if not TestCasePruneAPI.is_new(id)]

    @staticmethod
    def is_new(id):
        # it may belong to a problem that somebody is still editing
        try:
            return time.time() - os.path.getmtime(os.path.join(settings.TEST_CASE_DIR, id)) < 24 * 3600
        except FileNotFoundError:
            return False

    @staticmethod
    def delete_one(id):
        test_case_dir = os.path.join(settings.TEST_CASE_DIR, id)
        if os.path.isdir(test_case_dir):
            shutil.rmtree(test_case_dir, ignore_errors=True)


class CommitLogAPI(APIView):
    # The admin dashboard shows the history of this repository, one tab per branch.
    REPO = get_env("COMMIT_LOG_REPO", "mysh212/ParallelJudgeServer")
    API_BASE = f"https://api.github.com/repos/{REPO}"
    BRANCHES_CACHE_KEY = "commit_log:branches"
    COMMITS_CACHE_KEY_PREFIX = "commit_log:commits:"
    BRANCHES_TTL = 60 * 10
    COMMITS_TTL = 60 * 5
    COMMIT_LIMIT = 30

    def _headers(self):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "OnlineJudge-Admin"}
        token = get_env("GITHUB_TOKEN", "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _get_json(self, url, params=None):
        resp = requests.get(url, params=params, headers=self._headers(), timeout=(3, 8))
        if resp.status_code >= 400:
            raise RequestException(f"GitHub API returned status {resp.status_code}")
        return resp.json()

    def _list_branches(self):
        branches = cache.get(self.BRANCHES_CACHE_KEY)
        if branches is not None:
            return branches
        data = self._get_json(f"{self.API_BASE}/branches", {"per_page": 100})
        branches = [item["name"] for item in data]
        cache.set(self.BRANCHES_CACHE_KEY, branches, self.BRANCHES_TTL)
        return branches

    def get(self, request):
        branch = request.GET.get("branch", "").strip()
        try:
            if not branch:
                branches = self._list_branches()
                default_branch = "master" if "master" in branches else (branches[0] if branches else "")
                return self.success({"branches": branches, "default_branch": default_branch})

            branches = self._list_branches()
            if branch not in branches:
                return self.error("Branch does not exist")

            cache_key = self.COMMITS_CACHE_KEY_PREFIX + branch
            commits = cache.get(cache_key)
            if commits is None:
                data = self._get_json(f"{self.API_BASE}/commits",
                                      {"sha": branch, "per_page": self.COMMIT_LIMIT})
                commits = []
                for item in data:
                    github_author = item.get("author") or {}
                    commit_author = item["commit"]["author"]
                    commits.append({
                        "sha": item["sha"],
                        "short_sha": item["sha"][:7],
                        "title": item["commit"]["message"].splitlines()[0],
                        "message": item["commit"]["message"],
                        "author": github_author.get("login") or commit_author.get("name"),
                        "author_name": commit_author.get("name"),
                        "avatar_url": github_author.get("avatar_url"),
                        "date": commit_author.get("date"),
                        "url": item.get("html_url"),
                    })
                cache.set(cache_key, commits, self.COMMITS_TTL)
            return self.success({"branch": branch, "commits": commits})
        except (RequestException, ValueError, KeyError):
            return self.error("Failed to fetch commit log from GitHub")


class DashboardInfoAPI(APIView):
    @staff_role_required
    def get(self, request):
        today = datetime.today()
        today_submission_count = Submission.objects.filter(
            create_time__gte=datetime(today.year, today.month, today.day, 0, 0, tzinfo=dt_timezone.utc)).count()
        recent_contest_count = Contest.objects.exclude(end_time__lt=timezone.now()).count()
        judge_server_count = len(list(filter(lambda x: x.status == "normal", JudgeServer.objects.all())))
        return self.success({
            "user_count": User.objects.count(),
            "recent_contest_count": recent_contest_count,
            "today_submission_count": today_submission_count,
            "judge_server_count": judge_server_count,
            "env": {
                "FORCE_HTTPS": get_env("FORCE_HTTPS", default=False),
                "STATIC_CDN_HOST": get_env("STATIC_CDN_HOST", default="")
            }
        })
