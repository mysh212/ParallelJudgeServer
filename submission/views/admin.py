from account.decorators import super_admin_required
from judge.tasks import judge_task
# from judge.dispatcher import JudgeDispatcher
from utils.api import APIView
from ..models import JudgeStatus, Submission


class SubmissionRejudgeAPI(APIView):
    @super_admin_required
    def get(self, request):
        id = request.GET.get("id")
        if not id:
            return self.error("Parameter error, id is required")
        try:
            submission = Submission.objects.select_related("problem").get(id=id)
        except Submission.DoesNotExist:
            return self.error("Submission does not exists")
        if submission.contest_id and submission.result != JudgeStatus.SYSTEM_ERROR:
            return self.error("Submissions of contests can only be judged again after a system error")
        submission.statistic_info = {}
        submission.save(update_fields=["statistic_info"])

        judge_task.send(submission.id, submission.problem.id)
        return self.success()
