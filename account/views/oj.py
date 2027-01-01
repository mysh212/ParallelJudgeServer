import hashlib
import ipaddress
import logging
import os
import secrets
import time
from datetime import timedelta
from importlib import import_module
from urllib.parse import quote, quote_plus

import qrcode
from django.conf import settings
from django.contrib import auth
from django.db import transaction
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.utils.decorators import method_decorator
from django.utils.timezone import now
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_exempt
from otpauth import OtpAuth

from problem.models import Problem
from utils.cache import get_redis
from utils.constants import CacheKey, ContestRuleType
from options.options import SysOptions
from utils.api import APIView, validate_serializer, CSRFExemptAPIView
from utils.captcha import Captcha
from utils.images import image_suffix
from utils.shortcuts import rand_str, img2base64, datetime2str
from .. import oidc
from ..log import log_user_activity
from ..decorators import login_required
from ..models import User, UserProfile, AdminType
from ..serializers import (ApplyResetPasswordSerializer, ResetPasswordSerializer,
                           UserChangePasswordSerializer, UserLoginSerializer,
                           UserRegisterSerializer, UsernameOrEmailCheckSerializer,
                           RankInfoSerializer, UserChangeEmailSerializer, SSOSerializer,
                           OIDCUnlinkSerializer)
from ..serializers import (TwoFactorAuthCodeSerializer, UserProfileSerializer,
                           EditUserProfileSerializer, ImageUploadForm)
from ..tasks import send_email_async

logger = logging.getLogger(__name__)


class UserProfileAPI(APIView):
    @method_decorator(ensure_csrf_cookie)
    def get(self, request, **kwargs):
        """
        判断是否登录， 若登录返回用户信息
        """
        user = request.user
        if not user.is_authenticated:
            return self.success()
        username = request.GET.get("username")
        try:
            if username:
                user = User.objects.get(username=username, is_disabled=False)
            else:
                user = request.user
        except User.DoesNotExist:
            return self.error("User does not exist")
        return self.success(UserProfileSerializer(user.userprofile, private=user == request.user).data)

    @validate_serializer(EditUserProfileSerializer)
    @login_required
    def put(self, request):
        data = request.data
        user_profile = request.user.userprofile
        for k, v in data.items():
            setattr(user_profile, k, v)
        # the judge may update the results at the same time
        user_profile.save(update_fields=list(data))
        return self.success(UserProfileSerializer(user_profile, private=True).data)


class AvatarUploadAPI(APIView):
    request_parsers = ()

    @login_required
    def post(self, request):
        form = ImageUploadForm(request.POST, request.FILES)
        if form.is_valid():
            avatar = form.cleaned_data["image"]
        else:
            return self.error("Invalid file content")
        if avatar.size > 2 * 1024 * 1024:
            return self.error("Picture is too large")
        suffix = os.path.splitext(avatar.name)[-1].lower()
        if suffix not in [".gif", ".jpg", ".jpeg", ".bmp", ".png"]:
            return self.error("Unsupported file format")
        # the content decides, not the name
        suffix = image_suffix(avatar)
        if not suffix:
            return self.error("Invalid file content")

        name = rand_str(10) + suffix
        with open(os.path.join(settings.AVATAR_UPLOAD_DIR, name), "wb") as img:
            for chunk in avatar.chunks():
                img.write(chunk)
        user_profile = request.user.userprofile

        user_profile.avatar = f"{settings.AVATAR_URI_PREFIX}/{name}"
        user_profile.save(update_fields=["avatar"])
        return self.success("Succeeded")


class TwoFactorAuthAPI(APIView):
    @login_required
    def get(self, request):
        """
        Get QR code
        """
        user = request.user
        if user.two_factor_auth:
            return self.error("2FA is already turned on")
        token = rand_str()
        user.tfa_token = token
        user.save()

        label = f"{SysOptions.website_name_shortcut}:{user.username}"
        image = qrcode.make(OtpAuth(token).to_uri("totp", label, SysOptions.website_name.replace(" ", "")))
        return self.success(img2base64(image))

    @login_required
    @validate_serializer(TwoFactorAuthCodeSerializer)
    def post(self, request):
        """
        Open 2FA
        """
        code = request.data["code"]
        user = request.user
        if OtpAuth(user.tfa_token).valid_totp(code):
            user.two_factor_auth = True
            user.save()
            return self.success("Succeeded")
        else:
            return self.error("Invalid code")

    @login_required
    @validate_serializer(TwoFactorAuthCodeSerializer)
    def put(self, request):
        code = request.data["code"]
        user = request.user
        if not user.two_factor_auth:
            return self.error("2FA is already turned off")
        if OtpAuth(user.tfa_token).valid_totp(code):
            user.two_factor_auth = False
            user.save()
            return self.success("Succeeded")
        else:
            return self.error("Invalid code")


class CheckTFARequiredAPI(APIView):
    @validate_serializer(UsernameOrEmailCheckSerializer)
    def post(self, request):
        """
        Check TFA is required
        """
        data = request.data
        result = False
        if data.get("username"):
            try:
                user = User.objects.get(username=data["username"])
                result = user.two_factor_auth
            except User.DoesNotExist:
                pass
        return self.success({"result": result})


class UserLoginAPI(APIView):
    # wrong passwords or codes for one account from one address, then it has to wait
    max_failures = 10
    failure_ttl = 10 * 60

    @validate_serializer(UserLoginSerializer)
    def post(self, request):
        """
        User login api
        """
        key = self.failures_key(request)
        # Count before checking the password, so parallel requests can not exceed the limit
        redis = get_redis()
        with redis.pipeline() as pipe:
            pipe.set(key, 0, ex=self.failure_ttl, nx=True)
            pipe.incr(key)
            failures = pipe.execute()[1]
        if failures > self.max_failures:
            return self.error("Too many failed logins, please try again later")
        response = self.login(request)
        # request.user may be logged in as somebody else, only the result of this login matters
        if response.data["error"] is None:
            redis.delete(key)
        elif response.data["data"] == "tfa_required":
            with redis.pipeline() as pipe:
                pipe.decr(key)
                # the key may have expired in the meantime
                pipe.expire(key, self.failure_ttl)
                pipe.execute()
        return response

    @staticmethod
    def failures_key(request):
        username = request.data["username"]
        # The database ignores the case in its own way, so different names may be the same account
        user_id = User.objects.filter(username__iexact=username).values_list("id", flat=True).first()
        account = user_id or hashlib.sha256(username.lower().encode("utf-8")).hexdigest()
        address = request.ip
        try:
            ip = ipaddress.ip_address(address)
            if ip.version == 6 and not ip.ipv4_mapped:
                # one customer usually gets at least a /64
                address = ipaddress.ip_network(f"{ip}/64", strict=False).network_address
        except ValueError:
            pass
        return f"{CacheKey.login_failures}:{address}:{account}"

    def login(self, request):
        data = request.data
        user = auth.authenticate(username=data["username"], password=data["password"])
        # None is returned if username or password is wrong
        if user:
            if user.is_disabled:
                return self.error("Your account has been disabled")
            if not user.two_factor_auth:
                auth.login(request, user)
                log_user_activity(request, "login")
                return self.success("Succeeded")

            # `tfa_code` not in post data
            if user.two_factor_auth and "tfa_code" not in data:
                return self.error("tfa_required")

            if OtpAuth(user.tfa_token).valid_totp(data["tfa_code"]):
                auth.login(request, user)
                log_user_activity(request, "login", detail={"tfa": True})
                return self.success("Succeeded")
            else:
                return self.error("Invalid two factor verification code")
        else:
            return self.error("Invalid username or password")


class UserLogoutAPI(APIView):
    def get(self, request):
        user = request.user if request.user.is_authenticated else None
        auth.logout(request)
        log_user_activity(request, "logout", user=user)
        return self.success()


class UsernameOrEmailCheck(APIView):
    @validate_serializer(UsernameOrEmailCheckSerializer)
    def post(self, request):
        """
        check username or email is duplicate
        """
        data = request.data
        # True means already exist.
        result = {
            "username": False,
            "email": False
        }
        if data.get("username"):
            result["username"] = User.objects.filter(username__iexact=data["username"]).exists()
        if data.get("email"):
            result["email"] = User.objects.filter(email__iexact=data["email"]).exists()
        return self.success(result)


class UserRegisterAPI(APIView):
    @validate_serializer(UserRegisterSerializer)
    def post(self, request):
        """
        User register api
        """
        if not SysOptions.allow_register:
            return self.error("Register function has been disabled by admin")

        data = request.data
        data["username"] = data["username"].lower()
        data["email"] = data["email"].lower()
        captcha = Captcha(request)
        if not captcha.check(data["captcha"]):
            return self.error("Invalid captcha")
        if User.objects.filter(username__iexact=data["username"]).exists():
            return self.error("Username already exists")
        if User.objects.filter(email__iexact=data["email"]).exists():
            return self.error("Email already exists")
        user = User.objects.create(username=data["username"], email=data["email"])
        user.set_password(data["password"])
        user.save()
        UserProfile.objects.create(user=user)
        log_user_activity(request, "register", target=user.username, user=user)
        return self.success("Succeeded")


class UserChangeEmailAPI(APIView):
    @validate_serializer(UserChangeEmailSerializer)
    @login_required
    def post(self, request):
        data = request.data
        user = auth.authenticate(username=request.user.username, password=data["password"])
        if user:
            if user.two_factor_auth:
                if "tfa_code" not in data:
                    return self.error("tfa_required")
                if not OtpAuth(user.tfa_token).valid_totp(data["tfa_code"]):
                    return self.error("Invalid two factor verification code")
            data["new_email"] = data["new_email"].lower()
            if User.objects.filter(email__iexact=data["new_email"]).exists():
                return self.error("The email is owned by other account")
            old_email = user.email
            user.email = data["new_email"]
            user.save()
            log_user_activity(request, "change_email", target=user.username,
                              detail={"old_email": old_email, "new_email": user.email})
            return self.success("Succeeded")
        else:
            return self.error("Wrong password")


class UserChangePasswordAPI(APIView):
    @validate_serializer(UserChangePasswordSerializer)
    @login_required
    def post(self, request):
        """
        User change password api
        """
        data = request.data
        user = request.user
        if user.has_usable_password():
            user = auth.authenticate(username=user.username, password=data.get("old_password", ""))
            if not user:
                return self.error("Invalid old password")
        if user.two_factor_auth:
            if "tfa_code" not in data:
                return self.error("tfa_required")
            if not OtpAuth(user.tfa_token).valid_totp(data["tfa_code"]):
                return self.error("Invalid two factor verification code")
        user.set_password(data["new_password"])
        user.save()
        log_user_activity(request, "change_password", target=user.username)
        return self.success("Succeeded")


class ApplyResetPasswordAPI(APIView):
    @validate_serializer(ApplyResetPasswordSerializer)
    def post(self, request):
        if request.user.is_authenticated:
            return self.error("You have already logged in, are you kidding me? ")
        data = request.data
        captcha = Captcha(request)
        if not captcha.check(data["captcha"]):
            return self.error("Invalid captcha")
        try:
            user = User.objects.get(email__iexact=data["email"])
        except User.DoesNotExist:
            return self.error("User does not exist")
        except User.MultipleObjectsReturned:
            # imported users may share an address
            return self.error("Several users have this email, please ask the administrator")
        if user.reset_password_token_expire_time and 0 < int(
                (user.reset_password_token_expire_time - now()).total_seconds()) < 20 * 60:
            return self.error("You can only reset password once per 20 minutes")
        user.reset_password_token = rand_str()
        user.reset_password_token_expire_time = now() + timedelta(minutes=20)
        user.save()
        render_data = {
            "username": user.username,
            "website_name": SysOptions.website_name,
            "link": f"{SysOptions.website_base_url}/reset-password/{user.reset_password_token}"
        }
        email_html = render_to_string("reset_password_email.html", render_data)
        send_email_async.send(from_name=SysOptions.website_name_shortcut,
                              to_email=user.email,
                              to_name=user.username,
                              subject="Reset your password",
                              content=email_html)
        return self.success("Succeeded")


class ResetPasswordAPI(APIView):
    @validate_serializer(ResetPasswordSerializer)
    def post(self, request):
        data = request.data
        captcha = Captcha(request)
        if not captcha.check(data["captcha"]):
            return self.error("Invalid captcha")
        try:
            user = User.objects.get(reset_password_token=data["token"])
        except User.DoesNotExist:
            return self.error("Token does not exist")
        if user.reset_password_token_expire_time < now():
            return self.error("Token has expired")
        user.reset_password_token = None
        user.two_factor_auth = False
        user.set_password(data["password"])
        user.save()
        log_user_activity(request, "reset_password", target=user.username, user=user)
        return self.success("Succeeded")


class SessionManagementAPI(APIView):
    @login_required
    def get(self, request):
        engine = import_module(settings.SESSION_ENGINE)
        session_store = engine.SessionStore
        current_session = request.session.session_key
        session_keys = request.user.session_keys
        result = []
        modified = False
        for key in session_keys[:]:
            session = session_store(key)
            # session does not exist or is expiry
            if not session._session:
                session_keys.remove(key)
                modified = True
                continue

            s = {}
            if current_session == key:
                s["current_session"] = True
            s["ip"] = session["ip"]
            s["user_agent"] = session["user_agent"]
            s["last_activity"] = datetime2str(session["last_activity"])
            s["session_key"] = key
            result.append(s)
        if modified:
            request.user.save()
        return self.success(result)

    @login_required
    def delete(self, request):
        session_key = request.GET.get("session_key")
        if not session_key:
            return self.error("Parameter Error")
        request.session.delete(session_key)
        if session_key in request.user.session_keys:
            request.user.session_keys.remove(session_key)
            request.user.save()
            log_user_activity(request, "delete_session", target=request.user.username,
                              detail={"session_key": session_key})
            return self.success("Succeeded")
        else:
            return self.error("Invalid session_key")


class UserRankAPI(APIView):
    def get(self, request):
        rule_type = request.GET.get("rule")
        if rule_type not in ContestRuleType.choices():
            rule_type = ContestRuleType.ACM
        profiles = UserProfile.objects.filter(user__admin_type=AdminType.REGULAR_USER, user__is_disabled=False) \
            .select_related("user")
        if rule_type == ContestRuleType.ACM:
            profiles = profiles.filter(submission_number__gt=0).order_by("-accepted_number", "submission_number")
        else:
            profiles = profiles.filter(total_score__gt=0).order_by("-total_score")
        return self.success(self.paginate_data(request, profiles, RankInfoSerializer))


class ProfileProblemDisplayIDRefreshAPI(APIView):
    @login_required
    def get(self, request):
        with transaction.atomic():
            # the judge locks the user before it updates the results
            self.refresh(User.objects.select_for_update().get(id=request.user.id).userprofile)
        return self.success()

    def refresh(self, profile):
        acm_problems = profile.acm_problems_status.get("problems", {})
        oi_problems = profile.oi_problems_status.get("problems", {})
        ids = list(acm_problems.keys()) + list(oi_problems.keys())
        id_map = {str(k): v for k, v in Problem.objects.filter(id__in=ids).values_list("id", "_id")}
        for k, v in list(acm_problems.items()) + list(oi_problems.items()):
            # the problem may have been deleted
            v["_id"] = id_map.get(k, v["_id"])
        profile.save(update_fields=["acm_problems_status", "oi_problems_status"])


class OpenAPIAppkeyAPI(APIView):
    @login_required
    def post(self, request):
        user = request.user
        if not user.open_api:
            return self.error("OpenAPI function is truned off for you")
        api_appkey = rand_str()
        user.open_api_appkey = api_appkey
        user.save()
        return self.success({"appkey": api_appkey})


class SSOAPI(CSRFExemptAPIView):
    @login_required
    def get(self, request):
        token = rand_str()
        request.user.auth_token = token
        request.user.save()
        return self.success({"token": token})

    @method_decorator(csrf_exempt)
    @validate_serializer(SSOSerializer)
    def post(self, request):
        try:
            user = User.objects.get(auth_token=request.data["token"], is_disabled=False)
        except User.DoesNotExist:
            return self.error("User does not exist")
        return self.success({"username": user.username, "avatar": user.userprofile.avatar, "admin_type": user.admin_type})


class OIDCLoginAPI(APIView):
    def get(self, request):
        if not oidc.is_enabled():
            return self.error("OIDC login is not enabled")
        link = request.GET.get("link") == "1"
        if link and not request.user.is_authenticated:
            return self.error("Please login first")
        try:
            url = oidc.build_authorization_url(request, oidc.get_config(),
                                               link_user_id=request.user.id if link else None)
        except oidc.OIDCError as e:
            return self.error(str(e))
        return self.success({"url": url})


class OIDCUnlinkAPI(APIView):
    max_failures = 10
    failure_ttl = 10 * 60

    @validate_serializer(OIDCUnlinkSerializer)
    @login_required
    def post(self, request):
        user = request.user
        if not user.oidc_sub:
            return self.error("SSO account is not linked")
        if not user.has_usable_password():
            return self.error("Please set a password before unlinking SSO")
        key = f"{CacheKey.login_failures}:oidc-unlink:{user.id}:{request.ip}"
        redis = get_redis()
        with redis.pipeline() as pipe:
            pipe.set(key, 0, ex=self.failure_ttl, nx=True)
            pipe.incr(key)
            failures = pipe.execute()[1]
        if failures > self.max_failures:
            return self.error("Too many failed attempts, please try again later")
        if not user.check_password(request.data["password"]):
            return self.error("Invalid password")
        redis.delete(key)
        user.oidc_sub = None
        user.save(update_fields=["oidc_sub"])
        log_user_activity(request, "oidc_unlink", target=user.username)
        return self.success("Succeeded")


class OIDCCallbackAPI(View):
    def get(self, request):
        home = SysOptions.website_base_url.rstrip("/") + "/"

        def failed(message):
            return redirect(home + '?oidc_error=' + quote_plus(message))

        if not oidc.is_enabled():
            return failed("OIDC login is not enabled")

        code = request.GET.get("code")
        state = request.GET.get("state")
        auth_state = request.session.get(oidc.OIDC_SESSION_KEY)
        if (not isinstance(auth_state, dict) or not code or not state
                or not secrets.compare_digest(state, str(auth_state.get("state") or ""))):
            return failed("Invalid OIDC state")
        # Consume only after state matches so an unrelated cross-site request cannot cancel a login in progress
        request.session.pop(oidc.OIDC_SESSION_KEY, None)
        if time.time() - auth_state.get("created_at", 0) > oidc.STATE_TTL:
            return failed("Invalid OIDC state")

        link_user_id = auth_state.get("link_user_id")
        if link_user_id and (not request.user.is_authenticated or request.user.id != link_user_id):
            return failed("Please login first")

        try:
            if link_user_id:
                user = oidc.complete_link(request, code, auth_state)
            else:
                user = oidc.complete_login(request, code, auth_state)
        except oidc.OIDCError as e:
            return failed(str(e))
        except Exception:
            logger.exception("Unexpected OIDC login failure")
            return failed("OIDC login failed")
        if user.is_disabled:
            return failed("Your account has been disabled")

        auth.login(request, user)
        log_user_activity(request, "oidc_login", target=user.username,
                          detail={"linked": bool(link_user_id)})
        success = "linked" if link_user_id else "success"
        return redirect(home + "?oidc_login=" + success)
