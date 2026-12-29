from django.db import models
from utils.models import JSONField

from account.models import User
from contest.models import Contest
from utils.models import RichTextField
from utils.constants import Choices


class ProblemTag(models.Model):
    name = models.TextField()

    class Meta:
        db_table = "problem_tag"


class ProblemRuleType(Choices):
    ACM = "ACM"
    OI = "OI"


class ProblemDifficulty(object):
    High = "High"
    Mid = "Mid"
    Low = "Low"


class ProblemIOMode(Choices):
    standard = "Standard IO"
    file = "File IO"


class ProblemChecker(Choices):
    """How the judge server compares the output with the answer, see checker.py there"""
    default = "default"
    strict = "strict"
    wcmp = "wcmp"
    casewcmp = "casewcmp"
    lcmp = "lcmp"
    fcmp = "fcmp"
    ncmp = "ncmp"
    uncmp = "uncmp"
    rcmp4 = "rcmp4"
    rcmp6 = "rcmp6"
    rcmp9 = "rcmp9"
    nyesno = "nyesno"


def _default_io_mode():
    return {"io_mode": ProblemIOMode.standard, "input": "input.txt", "output": "output.txt"}


class Problem(models.Model):
    # display ID
    _id = models.TextField(db_index=True)
    contest = models.ForeignKey(Contest, null=True, on_delete=models.CASCADE)
    # for contest problem
    is_public = models.BooleanField(default=False)
    title = models.TextField()
    # HTML
    description = RichTextField()
    input_description = RichTextField()
    output_description = RichTextField()
    # [{input: "test", output: "123"}, {input: "test123", output: "456"}]
    samples = JSONField()
    test_case_id = models.TextField()
    # [{"input_name": "1.in", "output_name": "1.out", "score": 0}]
    test_case_score = JSONField()
    hint = RichTextField(null=True)
    languages = JSONField()
    template = JSONField()
    create_time = models.DateTimeField(auto_now_add=True)
    # we can not use auto_now here
    last_update_time = models.DateTimeField(null=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)
    # ms
    time_limit = models.IntegerField()
    # MB
    memory_limit = models.IntegerField()
    # io mode
    io_mode = JSONField(default=_default_io_mode)
    # not used if spj is enabled
    checker = models.TextField(default=ProblemChecker.default)
    # special judge related
    spj = models.BooleanField(default=False)
    spj_language = models.TextField(null=True)
    spj_code = models.TextField(null=True)
    spj_version = models.TextField(null=True)
    spj_compile_ok = models.BooleanField(default=False)
    rule_type = models.TextField()
    visible = models.BooleanField(default=True)
    difficulty = models.TextField()
    tags = models.ManyToManyField(ProblemTag)
    source = models.TextField(null=True)
    # for OI mode
    total_score = models.IntegerField(default=0)
    submission_number = models.BigIntegerField(default=0)
    accepted_number = models.BigIntegerField(default=0)
    # {JudgeStatus.ACCEPTED: 3, JudgeStaus.WRONG_ANSWER: 11}, the number means count
    statistic_info = JSONField(default=dict)
    share_submission = models.BooleanField(default=False)

    class Meta:
        db_table = "problem"
        unique_together = (("_id", "contest"),)
        constraints = [
            # NULL is not equal to NULL, so the line above does not cover public problems
            models.UniqueConstraint(fields=["_id"], condition=models.Q(contest__isnull=True),
                                    name="unique_public_display_id")
        ]
        ordering = ("create_time",)

    def add_submission_number(self):
        self.submission_number = models.F("submission_number") + 1
        self.save(update_fields=["submission_number"])

    def add_ac_number(self):
        self.accepted_number = models.F("accepted_number") + 1
        self.save(update_fields=["accepted_number"])


class ProblemListFolder(models.Model):
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True, default="")
    visible = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    create_time = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "problem_list_folder"
        ordering = ("order", "id")


class ProblemList(models.Model):
    title = models.CharField(max_length=128)
    description = models.TextField(blank=True, default="")
    folder = models.ForeignKey(ProblemListFolder, null=True, blank=True, related_name="problem_lists",
                               on_delete=models.SET_NULL)
    visible = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)
    create_time = models.DateTimeField(auto_now_add=True)
    last_update_time = models.DateTimeField(null=True)
    problems = models.ManyToManyField(Problem, through="ProblemListProblem", related_name="problem_lists")

    class Meta:
        db_table = "problem_list"
        ordering = ("create_time", "id")


class ProblemListProblem(models.Model):
    problem_list = models.ForeignKey(ProblemList, on_delete=models.CASCADE)
    problem = models.ForeignKey(Problem, on_delete=models.CASCADE)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "problem_list_problem"
        unique_together = ("problem_list", "problem")
        ordering = ("order", "id")
