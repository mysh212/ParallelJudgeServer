import random
from django.db.models import Q, Count
from utils.api import APIView
from account.decorators import check_contest_permission
from account.log import log_user_activity
from ..models import (ProblemTag, Problem, ProblemRuleType, ProblemList, ProblemListFolder,
                      ProblemListProblem)
from ..serializers import (ProblemSerializer, TagSerializer, ProblemSafeSerializer,
                           ProblemListSerializer, ProblemListFolderSerializer)
from ..utils import get_user_problem_status
from contest.models import ContestRuleType


class ProblemTagAPI(APIView):
    def get(self, request):
        qs = ProblemTag.objects
        keyword = request.GET.get("keyword")
        if keyword:
            qs = ProblemTag.objects.filter(name__icontains=keyword)
        tags = qs.annotate(problem_count=Count("problem")).filter(problem_count__gt=0)
        return self.success(TagSerializer(tags, many=True).data)


class PickOneAPI(APIView):
    def get(self, request):
        problems = Problem.objects.filter(contest_id__isnull=True, visible=True)
        count = problems.count()
        if count == 0:
            return self.error("No problem to pick")
        return self.success(problems[random.randint(0, count - 1)]._id)


class ProblemAPI(APIView):
    @staticmethod
    def _add_problem_status(request, queryset_values):
        if request.user.is_authenticated:
            profile = request.user.userprofile
            acm_problems_status = profile.acm_problems_status.get("problems", {})
            oi_problems_status = profile.oi_problems_status.get("problems", {})
            # paginate data
            results = queryset_values.get("results")
            if results is not None:
                problems = results
            else:
                problems = [queryset_values, ]
            for problem in problems:
                if problem["rule_type"] == ProblemRuleType.ACM:
                    problem["my_status"] = acm_problems_status.get(str(problem["id"]), {}).get("status")
                else:
                    problem["my_status"] = oi_problems_status.get(str(problem["id"]), {}).get("status")

    def get(self, request):
        # 问题详情页
        problem_id = request.GET.get("problem_id")
        if problem_id:
            try:
                problem = Problem.objects.select_related("created_by") \
                    .get(_id=problem_id, contest_id__isnull=True, visible=True)
                problem_data = ProblemSerializer(problem).data
                self._add_problem_status(request, problem_data)
                log_user_activity(request, "view_problem", target=problem._id,
                                  detail={"problem_id": problem.id, "title": problem.title})
                return self.success(problem_data)
            except Problem.DoesNotExist:
                return self.error("Problem does not exist")

        limit = request.GET.get("limit")
        if not limit:
            return self.error("Limit is needed")

        problems = Problem.objects.select_related("created_by").filter(contest_id__isnull=True, visible=True)
        # 按照标签筛选
        tag_text = request.GET.get("tag")
        if tag_text:
            problems = problems.filter(tags__name=tag_text)

        # 搜索的情况
        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            problems = problems.filter(Q(title__icontains=keyword) | Q(_id__icontains=keyword))

        # 难度筛选
        difficulty = request.GET.get("difficulty")
        if difficulty:
            problems = problems.filter(difficulty=difficulty)
        # 根据profile 为做过的题目添加标记
        data = self.paginate_data(request, problems, ProblemSerializer)
        self._add_problem_status(request, data)
        return self.success(data)


class ProblemListAPI(APIView):
    def get(self, request):
        qs = ProblemList.objects.filter(visible=True).select_related("created_by", "folder")
        status, solved = get_user_problem_status(request.user)

        list_id = request.GET.get("id")
        if list_id:
            try:
                problem_list = qs.filter(Q(folder__isnull=True) | Q(folder__visible=True)).get(id=list_id)
            except (ProblemList.DoesNotExist, ValueError):
                return self.error("Problem list does not exist")
            items = ProblemListProblem.objects.filter(problem_list=problem_list).select_related("problem")
            problems = [item.problem for item in items
                        if item.problem.visible and item.problem.contest_id is None]
            context = {"totals": {problem_list.id: len(problems)}}
            data = ProblemListSerializer(problem_list, context=context).data
            problem_data = ProblemSerializer(problems, many=True).data
            for problem in problem_data:
                problem["my_status"] = status.get(str(problem["id"]))
                problem["solved"] = str(problem["id"]) in solved
            data["problems"] = problem_data
            data["solved"] = sum(1 for p in problem_data if p["solved"])
            data["attempted"] = sum(1 for p in problem_data if p["my_status"] is not None)
            data["total"] = len(problem_data)
            return self.success(data)

        totals, solved_counts, attempted_counts = {}, {}, {}
        visible_lists = qs.filter(Q(folder__isnull=True) | Q(folder__visible=True))
        for item in ProblemListProblem.objects.filter(problem_list__in=visible_lists).select_related("problem"):
            if not item.problem.visible or item.problem.contest_id is not None:
                continue
            list_pk = item.problem_list_id
            problem_pk = str(item.problem_id)
            totals[list_pk] = totals.get(list_pk, 0) + 1
            if problem_pk in solved:
                solved_counts[list_pk] = solved_counts.get(list_pk, 0) + 1
            if problem_pk in status:
                attempted_counts[list_pk] = attempted_counts.get(list_pk, 0) + 1

        context = {"totals": totals, "solved": solved_counts, "attempted": attempted_counts}
        lists_by_folder = {}
        for pl in visible_lists:
            lists_by_folder.setdefault(pl.folder_id, []).append(ProblemListSerializer(pl, context=context).data)

        folders = []
        for folder in ProblemListFolder.objects.filter(visible=True):
            item = ProblemListFolderSerializer(folder).data
            item["lists"] = lists_by_folder.pop(folder.id, [])
            folders.append(item)
        return self.success({"results": folders, "uncategorized": lists_by_folder.pop(None, [])})


class ContestProblemAPI(APIView):
    def _add_problem_status(self, request, queryset_values):
        if request.user.is_authenticated:
            profile = request.user.userprofile
            if self.contest.rule_type == ContestRuleType.ACM:
                problems_status = profile.acm_problems_status.get("contest_problems", {})
            else:
                problems_status = profile.oi_problems_status.get("contest_problems", {})
            for problem in queryset_values:
                problem["my_status"] = problems_status.get(str(problem["id"]), {}).get("status")

    @check_contest_permission(check_type="problems")
    def get(self, request):
        problem_id = request.GET.get("problem_id")
        if problem_id:
            try:
                problem = Problem.objects.select_related("created_by").get(_id=problem_id,
                                                                           contest=self.contest,
                                                                           visible=True)
            except Problem.DoesNotExist:
                return self.error("Problem does not exist.")
            if self.contest.problem_details_permission(request.user):
                problem_data = ProblemSerializer(problem).data
                self._add_problem_status(request, [problem_data, ])
            else:
                problem_data = ProblemSafeSerializer(problem).data
            return self.success(problem_data)

        contest_problems = Problem.objects.select_related("created_by").filter(contest=self.contest, visible=True)
        if self.contest.problem_details_permission(request.user):
            data = ProblemSerializer(contest_problems, many=True).data
            self._add_problem_status(request, data)
        else:
            data = ProblemSafeSerializer(contest_problems, many=True).data
        return self.success(data)
