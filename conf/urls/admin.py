from django.urls import re_path

from ..views import SMTPAPI, JudgeServerAPI, WebsiteConfigAPI, TestCasePruneAPI, SMTPTestAPI
from ..views import CommitLogAPI, DashboardInfoAPI, OIDCConfigAPI, OIDCDiscoverAPI

urlpatterns = [
    re_path(r"^smtp/?$", SMTPAPI.as_view(), name="smtp_admin_api"),
    re_path(r"^smtp_test/?$", SMTPTestAPI.as_view(), name="smtp_test_api"),
    re_path(r"^website/?$", WebsiteConfigAPI.as_view(), name="website_config_api"),
    re_path(r"^oidc/?$", OIDCConfigAPI.as_view(), name="oidc_config_api"),
    re_path(r"^oidc/discover/?$", OIDCDiscoverAPI.as_view(), name="oidc_discover_api"),
    re_path(r"^judge_server/?$", JudgeServerAPI.as_view(), name="judge_server_api"),
    re_path(r"^prune_test_case/?$", TestCasePruneAPI.as_view(), name="prune_test_case_api"),
    re_path(r"^commit_log/?$", CommitLogAPI.as_view(), name="commit_log_api"),
    re_path(r"^dashboard_info", DashboardInfoAPI.as_view(), name="dashboard_info_api"),
]
