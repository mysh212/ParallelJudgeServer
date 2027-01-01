from django.urls import re_path

from ..views.admin import UserAdminAPI, GenerateUserAPI, UserActivityLogAPI

urlpatterns = [
    re_path(r"^user/?$", UserAdminAPI.as_view(), name="user_admin_api"),
    re_path(r"^generate_user/?$", GenerateUserAPI.as_view(), name="generate_user_api"),
    re_path(r"^user_activity_log/?$", UserActivityLogAPI.as_view(), name="user_activity_log_api"),
]
