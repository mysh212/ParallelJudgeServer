import os
import re
import xlsxwriter

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.http import HttpResponse
from django.contrib.auth.hashers import make_password

from submission.models import Submission
from utils.api import APIView, validate_serializer
from utils.shortcuts import rand_str

from ..decorators import super_admin_required, staff_role_required
from ..log import log_user_activity
from ..models import AdminType, ProblemPermission, User, UserProfile, UserActivityLog
from ..serializers import EditUserSerializer, UserAdminSerializer, GenerateUserSerializer
from ..serializers import ImportUserSeralizer


class UserAdminAPI(APIView):
    @validate_serializer(ImportUserSeralizer)
    @staff_role_required
    def post(self, request):
        """
        Import User
        """
        data = request.data["users"]

        user_list = []
        for user_data in data:
            if len(user_data) != 4 or len(user_data[0]) > 32:
                return self.error(f"Error occurred while processing data '{user_data}'")
            # like in all other places, names that only differ in case would block each other from logging in
            user_list.append(User(username=user_data[0].lower(), password=make_password(user_data[1]),
                                  email=user_data[2].lower()))

        try:
            with transaction.atomic():
                ret = User.objects.bulk_create(user_list)
                UserProfile.objects.bulk_create([UserProfile(user=ret[i], real_name=data[i][3]) for i in range(len(ret))])
            log_user_activity(request, "admin_import_users", detail={"count": len(ret)})
            return self.success()
        except IntegrityError as e:
            # Extract detail from exception message
            #    duplicate key value violates unique constraint "user_username_key"
            #    DETAIL:  Key (username)=(root11) already exists.
            msg = str(e)
            return self.error(msg.split("\n")[1] if "\n" in msg else msg)

    @validate_serializer(EditUserSerializer)
    @staff_role_required
    def put(self, request):
        """
        Edit user api
        """
        data = request.data
        try:
            user = User.objects.get(id=data["id"])
        except User.DoesNotExist:
            return self.error("User does not exist")
        if (not request.user.is_super_admin() and
                (user.is_super_admin() or data["admin_type"] == AdminType.SUPER_ADMIN)):
            return self.error("Permission denied")
        if User.objects.filter(username__iexact=data["username"]).exclude(id=user.id).exists():
            return self.error("Username already exists")
        oidc_sub = (data.get("oidc_sub") or "").strip() or None
        if oidc_sub and User.objects.filter(oidc_sub=oidc_sub).exclude(id=user.id).exists():
            return self.error("SSO identity is already linked to another user")
        if ("oidc_sub" in data and not oidc_sub and user.oidc_sub and
                not user.has_usable_password() and not data.get("password")):
            return self.error("Please set a password before unlinking SSO")
        email = (data["email"] or "").lower() or None
        # imported users may have the same address or a wrong one, it must be possible to edit them nevertheless
        if email and email != (user.email or "").lower():
            try:
                validate_email(email)
            except ValidationError:
                return self.error("Invalid email")
            if User.objects.filter(email__iexact=email).exclude(id=user.id).exists():
                return self.error("Email already exists")

        pre_username = user.username
        user.username = data["username"].lower()
        user.email = email
        if "oidc_sub" in data:
            user.oidc_sub = oidc_sub
        user.admin_type = data["admin_type"]
        user.is_disabled = data["is_disabled"]

        if data["admin_type"] == AdminType.ADMIN:
            user.problem_permission = data["problem_permission"]
        elif data["admin_type"] in (AdminType.STAFF, AdminType.SUPER_ADMIN):
            user.problem_permission = ProblemPermission.ALL
        else:
            user.problem_permission = ProblemPermission.NONE

        if data["password"]:
            user.set_password(data["password"])

        if data["open_api"]:
            # Avoid reset user appkey after saving changes
            if not user.open_api:
                user.open_api_appkey = rand_str()
        else:
            user.open_api_appkey = None
        user.open_api = data["open_api"]

        if data["two_factor_auth"]:
            # Avoid reset user tfa_token after saving changes
            if not user.two_factor_auth:
                user.tfa_token = rand_str()
        else:
            user.tfa_token = None

        user.two_factor_auth = data["two_factor_auth"]

        user.save()
        if pre_username != user.username:
            Submission.objects.filter(username=pre_username).update(username=user.username)

        UserProfile.objects.filter(user=user).update(real_name=data["real_name"])
        log_user_activity(request, "admin_edit_user", target=user.username,
                          detail={"user_id": user.id, "admin_type": user.admin_type,
                                  "problem_permission": user.problem_permission,
                                  "is_disabled": user.is_disabled})
        return self.success(UserAdminSerializer(user).data)

    @staff_role_required
    def get(self, request):
        """
        User list api / Get user by id
        """
        user_id = request.GET.get("id")
        if user_id:
            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                return self.error("User does not exist")
            return self.success(UserAdminSerializer(user).data)

        user = User.objects.all().order_by("-create_time")

        keyword = request.GET.get("keyword", None)
        if keyword:
            user = user.filter(Q(username__icontains=keyword) |
                               Q(userprofile__real_name__icontains=keyword) |
                               Q(email__icontains=keyword))
        return self.success(self.paginate_data(request, user, UserAdminSerializer))

    @super_admin_required
    def delete(self, request):
        id = request.GET.get("id")
        if not id:
            return self.error("Invalid Parameter, id is required")
        ids = id.split(",")
        if str(request.user.id) in ids:
            return self.error("Current user can not be deleted")
        users = list(User.objects.filter(id__in=ids).values_list("username", flat=True))
        User.objects.filter(id__in=ids).delete()
        log_user_activity(request, "admin_delete_user", detail={"user_ids": ids, "usernames": users})
        return self.success()


class GenerateUserAPI(APIView):
    @staff_role_required
    def get(self, request):
        """
        download users excel
        """
        file_id = request.GET.get("file_id")
        if not file_id:
            return self.error("Invalid Parameter, file_id is required")
        if not re.match(r"^[a-zA-Z0-9]+$", file_id):
            return self.error("Illegal file_id")
        file_path = f"/tmp/{file_id}.xlsx"
        if not os.path.isfile(file_path):
            return self.error("File does not exist")
        with open(file_path, "rb") as f:
            raw_data = f.read()
        os.remove(file_path)
        response = HttpResponse(raw_data)
        response["Content-Disposition"] = "attachment; filename=users.xlsx"
        response["Content-Type"] = "application/xlsx"
        return response

    @validate_serializer(GenerateUserSerializer)
    @staff_role_required
    def post(self, request):
        """
        Generate User
        """
        data = request.data
        number_max_length = max(len(str(data["number_from"])), len(str(data["number_to"])))
        if number_max_length + len(data["prefix"]) + len(data["suffix"]) > 32:
            return self.error("Username should not more than 32 characters")
        if data["number_from"] > data["number_to"]:
            return self.error("Start number must be lower than end number")

        file_id = rand_str(8)
        filename = f"/tmp/{file_id}.xlsx"
        workbook = xlsxwriter.Workbook(filename)
        worksheet = workbook.add_worksheet()
        worksheet.set_column("A:B", 20)
        worksheet.write("A1", "Username")
        worksheet.write("B1", "Password")
        i = 1

        user_list = []
        for number in range(data["number_from"], data["number_to"] + 1):
            raw_password = rand_str(data["password_length"])
            user = User(username=f"{data['prefix']}{number}{data['suffix']}".lower(), password=make_password(raw_password))
            user.raw_password = raw_password
            user_list.append(user)

        try:
            with transaction.atomic():

                ret = User.objects.bulk_create(user_list)
                UserProfile.objects.bulk_create([UserProfile(user=user) for user in ret])
                for item in user_list:
                    worksheet.write_string(i, 0, item.username)
                    worksheet.write_string(i, 1, item.raw_password)
                    i += 1
                workbook.close()
                return self.success({"file_id": file_id})
        except IntegrityError as e:
            # Extract detail from exception message
            #    duplicate key value violates unique constraint "user_username_key"
            #    DETAIL:  Key (username)=(root11) already exists.
            msg = str(e)
            return self.error(msg.split("\n")[1] if "\n" in msg else msg)


class UserActivityLogAPI(APIView):
    @super_admin_required
    def get(self, request):
        qs = UserActivityLog.objects.select_related("user").all()
        action = request.GET.get("action")
        username = request.GET.get("username")
        keyword = request.GET.get("keyword")
        user_id = request.GET.get("user_id")
        if action:
            qs = qs.filter(action=action)
        if username:
            qs = qs.filter(username__icontains=username)
        if user_id:
            qs = qs.filter(user_id=user_id)
        if keyword:
            qs = qs.filter(Q(username__icontains=keyword) | Q(action__icontains=keyword) | Q(target__icontains=keyword) | Q(path__icontains=keyword) | Q(ip__icontains=keyword))
        data = self.paginate_data(request, qs)
        data["results"] = [{
            "id": obj.id,
            "user_id": obj.user_id,
            "username": obj.username,
            "action": obj.action,
            "ip": obj.ip,
            "user_agent": obj.user_agent,
            "path": obj.path,
            "method": obj.method,
            "target": obj.target,
            "detail": obj.detail,
            "create_time": obj.create_time.isoformat() if obj.create_time else None,
        } for obj in data["results"]]
        return self.success(data)
