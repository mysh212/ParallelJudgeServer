from django.db import transaction
from django.db.models import Max
from django.utils.timezone import now

from account.decorators import problem_permission_required
from account.log import log_user_activity
from utils.api import APIView, validate_serializer

from ..models import Problem, ProblemList, ProblemListFolder, ProblemListProblem
from ..serializers import (CreateProblemListSerializer, CreateProblemListFolderSerializer,
                           EditProblemListSerializer, EditProblemListFolderSerializer,
                           ProblemListAdminSerializer, ProblemListFolderSerializer,
                           ProblemListProblemsSerializer)


def _check_folder(folder_id):
    if folder_id is None:
        return None
    try:
        return ProblemListFolder.objects.get(id=folder_id)
    except (ProblemListFolder.DoesNotExist, ValueError):
        return False


def _public_problem_ids(problem_ids):
    return set(Problem.objects.filter(id__in=problem_ids, contest_id__isnull=True, visible=True)
               .values_list("id", flat=True))


class ProblemListFolderAdminAPI(APIView):
    @problem_permission_required
    def get(self, request):
        folder_id = request.GET.get("id")
        if folder_id:
            try:
                return self.success(ProblemListFolderSerializer(ProblemListFolder.objects.get(id=folder_id)).data)
            except (ProblemListFolder.DoesNotExist, ValueError):
                return self.error("Problem list folder does not exist")
        return self.success(ProblemListFolderSerializer(ProblemListFolder.objects.all(), many=True).data)

    @problem_permission_required
    @validate_serializer(CreateProblemListFolderSerializer)
    def post(self, request):
        if not request.user.can_mgmt_all_problem():
            return self.error("Permission denied")
        folder = ProblemListFolder.objects.create(**request.data)
        return self.success(ProblemListFolderSerializer(folder).data)

    @problem_permission_required
    @validate_serializer(EditProblemListFolderSerializer)
    def put(self, request):
        if not request.user.can_mgmt_all_problem():
            return self.error("Permission denied")
        data = request.data
        try:
            folder = ProblemListFolder.objects.get(id=data["id"])
        except ProblemListFolder.DoesNotExist:
            return self.error("Problem list folder does not exist")
        for key in ("name", "description", "visible", "order"):
            setattr(folder, key, data[key])
        folder.save()
        log_user_activity(request, "admin_edit_problem_list_folder", target=folder.name, detail={"folder_id": folder.id})
        return self.success(ProblemListFolderSerializer(folder).data)

    @problem_permission_required
    def delete(self, request):
        if not request.user.can_mgmt_all_problem():
            return self.error("Permission denied")
        folder_id = request.GET.get("id")
        try:
            folder = ProblemListFolder.objects.get(id=folder_id)
        except (ProblemListFolder.DoesNotExist, ValueError):
            return self.error("Problem list folder does not exist")
        folder.delete()
        return self.success()


class ProblemListAdminAPI(APIView):
    @problem_permission_required
    def get(self, request):
        qs = ProblemList.objects.all().select_related("created_by", "folder")
        list_id = request.GET.get("id")
        if list_id:
            try:
                problem_list = qs.get(id=list_id)
            except (ProblemList.DoesNotExist, ValueError):
                return self.error("Problem list does not exist")
            if not request.user.can_mgmt_all_problem() and problem_list.created_by != request.user:
                return self.error("Permission denied")
            data = ProblemListAdminSerializer(problem_list).data
            items = ProblemListProblem.objects.filter(problem_list=problem_list).select_related("problem")
            data["problems"] = [{
                "id": item.problem_id,
                "_id": item.problem._id,
                "title": item.problem.title,
                "order": item.order
            } for item in items]
            return self.success(data)

        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            qs = qs.filter(title__icontains=keyword)
        folder_id = request.GET.get("folder_id")
        if folder_id:
            qs = qs.filter(folder_id=folder_id)
        if not request.user.can_mgmt_all_problem():
            qs = qs.filter(created_by=request.user)
        qs = qs.order_by("-create_time", "-id")
        return self.success(self.paginate_data(request, qs, ProblemListAdminSerializer))

    @problem_permission_required
    @validate_serializer(CreateProblemListSerializer)
    def post(self, request):
        data = request.data
        folder = _check_folder(data.get("folder_id"))
        if folder is False:
            return self.error("Problem list folder does not exist")
        problem_list = ProblemList.objects.create(title=data["title"], description=data["description"],
                                                  folder=folder, created_by=request.user)
        log_user_activity(request, "admin_edit_problem_list", target=problem_list.title,
                          detail={"problem_list_id": problem_list.id, "problem_ids": requested_ids, "append": append})
        return self.success(ProblemListAdminSerializer(problem_list).data)

    @problem_permission_required
    @validate_serializer(EditProblemListSerializer)
    def put(self, request):
        data = request.data
        try:
            problem_list = ProblemList.objects.get(id=data["id"])
        except ProblemList.DoesNotExist:
            return self.error("Problem list does not exist")
        if not request.user.can_mgmt_all_problem() and problem_list.created_by != request.user:
            return self.error("Permission denied")
        folder = _check_folder(data.get("folder_id"))
        if folder is False:
            return self.error("Problem list folder does not exist")
        problem_list.title = data["title"]
        problem_list.description = data["description"]
        problem_list.folder = folder
        problem_list.visible = data["visible"]
        problem_list.save()
        log_user_activity(request, "admin_edit_problem_list", target=problem_list.title, detail={"problem_list_id": problem_list.id})
        return self.success(ProblemListAdminSerializer(problem_list).data)

    @problem_permission_required
    def delete(self, request):
        list_id = request.GET.get("id")
        try:
            problem_list = ProblemList.objects.get(id=list_id)
        except (ProblemList.DoesNotExist, ValueError):
            return self.error("Problem list does not exist")
        if not request.user.can_mgmt_all_problem() and problem_list.created_by != request.user:
            return self.error("Permission denied")
        pid = problem_list.id
        title = problem_list.title
        problem_list.delete()
        log_user_activity(request, "admin_delete_problem_list", target=title, detail={"problem_list_id": pid})
        return self.success()


class ProblemListProblemAdminAPI(APIView):
    @problem_permission_required
    @validate_serializer(ProblemListProblemsSerializer)
    def post(self, request):
        """Append public problems to a problem list."""
        return self._set_problems(request, append=True)

    @problem_permission_required
    @validate_serializer(ProblemListProblemsSerializer)
    def put(self, request):
        """Replace the ordered problems in a problem list."""
        return self._set_problems(request, append=False)

    @problem_permission_required
    def delete(self, request):
        list_id = request.GET.get("problem_list_id")
        problem_id = request.GET.get("problem_id")
        try:
            problem_list = ProblemList.objects.get(id=list_id)
        except (ProblemList.DoesNotExist, ValueError):
            return self.error("Problem list does not exist")
        if not request.user.can_mgmt_all_problem() and problem_list.created_by != request.user:
            return self.error("Permission denied")
        ProblemListProblem.objects.filter(problem_list=problem_list, problem_id=problem_id).delete()
        log_user_activity(request, "admin_edit_problem_list", target=problem_list.title,
                          detail={"problem_list_id": problem_list.id, "removed_problem_id": problem_id})
        return self.success()

    def _set_problems(self, request, append):
        data = request.data
        try:
            problem_list = ProblemList.objects.get(id=data["problem_list_id"])
        except ProblemList.DoesNotExist:
            return self.error("Problem list does not exist")
        if not request.user.can_mgmt_all_problem() and problem_list.created_by != request.user:
            return self.error("Permission denied")
        requested_ids = list(dict.fromkeys(data["problem_ids"]))
        valid_ids = _public_problem_ids(requested_ids)
        invalid = [pid for pid in requested_ids if pid not in valid_ids]
        if invalid:
            return self.error("Some problems do not exist or are not public")

        with transaction.atomic():
            if append:
                existing = set(ProblemListProblem.objects.filter(problem_list=problem_list)
                               .values_list("problem_id", flat=True))
                next_order = (ProblemListProblem.objects.filter(problem_list=problem_list)
                              .aggregate(Max("order"))["order__max"] or 0) + 1
                to_create = [ProblemListProblem(problem_list=problem_list, problem_id=pid, order=next_order + i)
                             for i, pid in enumerate(requested_ids) if pid not in existing]
                ProblemListProblem.objects.bulk_create(to_create)
            else:
                ProblemListProblem.objects.filter(problem_list=problem_list).delete()
                ProblemListProblem.objects.bulk_create([
                    ProblemListProblem(problem_list=problem_list, problem_id=pid, order=i + 1)
                    for i, pid in enumerate(requested_ids)
                ])
            problem_list.last_update_time = now()
            problem_list.save(update_fields=["last_update_time"])
        return self.success()
