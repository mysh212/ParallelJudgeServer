from django.conf import settings
from django.db import connection
from django.utils.timezone import now
from django.utils.deprecation import MiddlewareMixin

from utils.api import JSONResponse
from account.models import User


class APITokenAuthMiddleware(MiddlewareMixin):
    def process_request(self, request):
        appkey = request.META.get("HTTP_APPKEY")
        if appkey:
            try:
                request.user = User.objects.get(open_api_appkey=appkey, open_api=True, is_disabled=False)
                request.csrf_processing_done = True
                request.auth_method = "api_key"
            except User.DoesNotExist:
                pass


def get_client_ip(request):
    # The configured header is normally X-Forwarded-For. The bundled nginx also
    # always sets X-Real-IP, so use it as a fallback when the primary header is absent.
    ip = request.META.get(settings.IP_HEADER) or request.META.get("HTTP_X_REAL_IP") \
        or request.META.get("REMOTE_ADDR")
    if not ip:
        return ip
    # In a comma-separated chain (X-Forwarded-For or nginx's X-Real-IP carrying it),
    # trust the right-most value appended by our reverse proxy.
    # Ensure the proxy overwrites/strips client-supplied forwarded headers.
    return ip.split(",")[-1].strip()


class SessionRecordMiddleware(MiddlewareMixin):
    def process_request(self, request):
        request.ip = get_client_ip(request)
        if request.user.is_authenticated:
            session = request.session
            session["user_agent"] = request.META.get("HTTP_USER_AGENT", "")
            session["ip"] = request.ip
            session["last_activity"] = now()
            user_sessions = request.user.session_keys
            if session.session_key not in user_sessions:
                user_sessions.append(session.session_key)
                request.user.save(update_fields=["session_keys"])


class AdminRoleRequiredMiddleware(MiddlewareMixin):
    def process_request(self, request):
        path = request.path_info
        if path.startswith("/admin/") or path.startswith("/api/admin/"):
            user = request.user
            if not (user.is_authenticated and user.is_admin_role() and not user.is_disabled):
                return JSONResponse.response({"error": "login-required", "data": "Please login in first"})


class LogSqlMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        print("\033[94m", "#" * 30, "\033[0m")
        time_threshold = 0.03
        for query in connection.queries:
            if float(query["time"]) > time_threshold:
                print("\033[93m", query, "\n", "-" * 30, "\033[0m")
            else:
                print(query, "\n", "-" * 30)
        return response
