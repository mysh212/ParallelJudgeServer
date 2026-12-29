import copy
import glob
import hashlib
import io
import json
import os
import shutil
import tempfile
from datetime import timedelta
from unittest import mock
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from account.models import AdminType, ProblemPermission, User
from utils.api.tests import APITestCase

from .models import ProblemTag, ProblemIOMode
from .models import Problem, ProblemRuleType
from contest.models import Contest
from contest.tests import DEFAULT_CONTEST_DATA

from .views.admin import TestCaseAPI
from .utils import parse_problem_template

DEFAULT_PROBLEM_DATA = {"_id": "A-110", "title": "test", "description": "<p>test</p>", "input_description": "test",
                        "output_description": "test", "time_limit": 1000, "memory_limit": 256, "difficulty": "Low",
                        "visible": True, "tags": ["test"], "languages": ["C", "C++", "Java", "Python3"], "template": {},
                        "samples": [{"input": "test", "output": "test"}], "spj": False, "spj_language": "C",
                        "spj_code": "", "spj_compile_ok": True, "test_case_id": "499b26290cc7994e0b497212e842ea85",
                        "test_case_score": [{"output_name": "1.out", "input_name": "1.in", "output_size": 0,
                                             "stripped_output_md5": "d41d8cd98f00b204e9800998ecf8427e",
                                             "input_size": 0, "score": 0}],
                        "io_mode": {"io_mode": ProblemIOMode.standard, "input": "input.txt", "output": "output.txt"},
                        "share_submission": False,
                        "rule_type": "ACM", "hint": "<p>test</p>", "source": "test"}


class ProblemCreateTestBase(APITestCase):
    @staticmethod
    def add_problem(problem_data, created_by):
        data = copy.deepcopy(problem_data)
        if data["spj"]:
            if not data["spj_language"] or not data["spj_code"]:
                raise ValueError("Invalid spj")
            data["spj_version"] = hashlib.md5(
                (data["spj_language"] + ":" + data["spj_code"]).encode("utf-8")).hexdigest()
        else:
            data["spj_language"] = None
            data["spj_code"] = None
        if data["rule_type"] == ProblemRuleType.OI:
            total_score = 0
            for item in data["test_case_score"]:
                if item["score"] <= 0:
                    raise ValueError("invalid score")
                else:
                    total_score += item["score"]
            data["total_score"] = total_score
        data["created_by"] = created_by
        tags = data.pop("tags")

        data["languages"] = list(data["languages"])

        problem = Problem.objects.create(**data)

        for item in tags:
            try:
                tag = ProblemTag.objects.get(name=item)
            except ProblemTag.DoesNotExist:
                tag = ProblemTag.objects.create(name=item)
            problem.tags.add(tag)
        return problem


class ProblemTagListAPITest(APITestCase):
    def test_get_tag_list(self):
        ProblemTag.objects.create(name="name1")
        ProblemTag.objects.create(name="name2")
        resp = self.client.get(self.reverse("problem_tag_list_api"))
        self.assertSuccess(resp)


class TestCaseUploadAPITest(APITestCase):
    def setUp(self):
        self.api = TestCaseAPI()
        self.url = self.reverse("test_case_api")
        self.create_super_admin()

    def test_filter_file_name(self):
        self.assertEqual(self.api.filter_name_list(["1.in", "1.out", "2.in", ".DS_Store"], spj=False),
                         ["1.in", "1.out"])
        self.assertEqual(self.api.filter_name_list(["2.in", "2.out"], spj=False), [])

        self.assertEqual(self.api.filter_name_list(["1.in", "1.out", "2.in"], spj=True), ["1.in", "2.in"])
        self.assertEqual(self.api.filter_name_list(["2.in", "3.in"], spj=True), [])

    def make_test_case_zip(self):
        base_dir = os.path.join("/tmp", "test_case")
        shutil.rmtree(base_dir, ignore_errors=True)
        os.mkdir(base_dir)
        file_names = ["1.in", "1.out", "2.in", ".DS_Store"]
        for item in file_names:
            with open(os.path.join(base_dir, item), "w", encoding="utf-8") as f:
                f.write(item + "\n" + item + "\r\n" + "end")
        zip_file = os.path.join(base_dir, "test_case.zip")
        with ZipFile(os.path.join(base_dir, "test_case.zip"), "w") as f:
            for item in file_names:
                f.write(os.path.join(base_dir, item), item)
        return zip_file

    def test_upload_spj_test_case_zip(self):
        with open(self.make_test_case_zip(), "rb") as f:
            resp = self.client.post(self.url,
                                    data={"spj": "true", "file": f}, format="multipart")
            self.assertSuccess(resp)
            data = resp.data["data"]
            self.assertEqual(data["spj"], True)
            # 2.out does not exist
            self.assertEqual([item.get("output_name") for item in data["info"]], ["1.out", None])
            test_case_dir = os.path.join(settings.TEST_CASE_DIR, data["id"])
            self.assertTrue(os.path.exists(test_case_dir))
            for item in data["info"]:
                name = item["input_name"]
                with open(os.path.join(test_case_dir, name), "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), name + "\n" + name + "\n" + "end")

    def test_upload_test_case_zip(self):
        with open(self.make_test_case_zip(), "rb") as f:
            resp = self.client.post(self.url,
                                    data={"spj": "false", "file": f}, format="multipart")
            self.assertSuccess(resp)
            data = resp.data["data"]
            self.assertEqual(data["spj"], False)
            test_case_dir = os.path.join(settings.TEST_CASE_DIR, data["id"])
            self.assertTrue(os.path.exists(test_case_dir))
            for item in data["info"]:
                name = item["input_name"]
                with open(os.path.join(test_case_dir, name), "r", encoding="utf-8") as f:
                    self.assertEqual(f.read(), name + "\n" + name + "\n" + "end")

    def upload(self, content, url=None, **data):
        before = set(glob.glob("/tmp/*.zip")) | set(os.listdir(settings.TEST_CASE_DIR))
        resp = self.client.post(url or self.url, format="multipart", data={"file": SimpleUploadedFile("a.zip", content), **data})
        self.assertFailed(resp)
        self.assertEqual(set(glob.glob("/tmp/*.zip")) | set(os.listdir(settings.TEST_CASE_DIR)), before)
        return resp.data["data"]

    def make_zip(self, **files):
        file = io.BytesIO()
        with ZipFile(file, "w", ZIP_DEFLATED) as f:
            for name, content in files.items():
                f.writestr(name, content)
        return file.getvalue()

    def test_broken_zip(self):
        content = b"0123456789" * 10
        file = self.make_zip(**{"1.in": content, "1.out": b"1"})
        # the checksum is wrong
        broken = bytearray(file)
        broken[40] ^= 255
        for item in (b"no zip", bytes(broken)):
            self.assertEqual(self.upload(item, spj="false"), "Bad zip file")
        self.assertEqual(self.upload(b"no zip", self.reverse("import_problem_api")), "Bad zip file")

    def test_zip_bomb(self):
        file = self.make_zip(**{"1.in": b"0" * 5000, "1.out": b"1"})
        self.assertLess(len(file), 1000)
        for name in ("MAX_FILE_SIZE", "MAX_TOTAL_SIZE"):
            with mock.patch(f"problem.views.admin.{name}", 5000 - (name == "MAX_FILE_SIZE")):
                self.assertEqual(self.upload(file, spj="false"), "The files in the zip file are too large")

    def test_download(self):
        file = self.make_zip(**{"1.in": b"1\r\n", "1.out": b"2"})
        with tempfile.TemporaryDirectory() as tmp, self.settings(TEST_CASE_DIR=tmp):
            resp = self.client.post(self.url, {"spj": "false", "file": SimpleUploadedFile("a.zip", file)}, format="multipart")
            test_case_id = resp.data["data"]["id"]
            data = dict(copy.deepcopy(DEFAULT_PROBLEM_DATA), test_case_id=test_case_id)
            problem = self.client.post(self.reverse("problem_admin_api"), data).data["data"]
            resp = self.client.get(self.url, {"problem_id": problem["id"]})
            content = b"".join(resp.streaming_content)
            self.assertEqual(int(resp["Content-Length"]), len(content))
            with ZipFile(io.BytesIO(content)) as f:
                self.assertEqual(f.read("1.in"), b"1\n")
                self.assertEqual(f.namelist(), ["1.in", "1.out", "info"])
            self.assertEqual(sorted(os.listdir(os.path.join(tmp, test_case_id))), ["1.in", "1.out", "info"])


class ProblemAdminAPITest(APITestCase):
    def setUp(self):
        self.url = self.reverse("problem_admin_api")
        self.create_super_admin()
        self.data = copy.deepcopy(DEFAULT_PROBLEM_DATA)

    def test_create_problem(self):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        return resp

    def test_duplicate_display_id(self):
        self.test_create_problem()

        resp = self.client.post(self.url, data=self.data)
        self.assertFailed(resp, "Display ID already exists")

    def test_same_display_id_at_the_same_time(self):
        other = self.client.post(self.url, data=dict(self.data, _id="other", tags=["old"])).data["data"]

        def create(*args):
            # another request that finishes after the check of the display ID
            Problem.objects.filter(id=other["id"]).update(_id=self.data["_id"])

        with mock.patch("problem.views.admin.ProblemBase.common_checks", side_effect=create):
            self.assertFailed(self.client.post(self.url, data=self.data), "Display ID already exists")
        self.assertEqual(Problem.objects.count(), 1)

    def test_checker(self):
        resp = self.test_create_problem()
        self.assertEqual(resp.data["data"]["checker"], "default")

        data = dict(self.data, _id="A-111", checker="wcmp")
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["checker"], "wcmp")

        resp = self.client.post(self.url, data=dict(data, _id="A-112", checker="unknown"))
        self.assertDictEqual(resp.data, {"error": "invalid-checker", "data": resp.data["data"]})

    def test_spj(self):
        data = copy.deepcopy(self.data)
        data["spj"] = True

        resp = self.client.post(self.url, data)
        self.assertFailed(resp, "Invalid spj")

        data["spj_code"] = "test"
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)

    def test_get_problem(self):
        self.test_create_problem()
        resp = self.client.get(self.url)
        self.assertSuccess(resp)

    def test_get_one_problem(self):
        problem_id = self.test_create_problem().data["data"]["id"]
        resp = self.client.get(self.url + "?id=" + str(problem_id))
        self.assertSuccess(resp)

    def test_edit_problem(self):
        problem_id = self.test_create_problem().data["data"]["id"]
        data = copy.deepcopy(self.data)
        data["id"] = problem_id
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

    def test_edit_does_not_overwrite_statistics(self):
        problem_id = self.test_create_problem().data["data"]["id"]

        def judged(*args):
            Problem.objects.filter(id=problem_id).update(submission_number=5)

        with mock.patch("problem.views.admin.ProblemBase.common_checks", side_effect=judged):
            self.assertSuccess(self.client.put(self.url, data=dict(self.data, id=problem_id, title="new")))
        problem = Problem.objects.get(id=problem_id)
        self.assertEqual((problem.submission_number, problem.title), (5, "new"))

    def test_duplicate_tags(self):
        # two problems with the same new tag were created at the same time
        for _ in range(2):
            ProblemTag.objects.create(name="test")
        self.test_create_problem()
        self.test_edit_problem_with_tag()

    def test_edit_problem_with_tag(self):
        problem = Problem.objects.first() or Problem.objects.get(id=self.test_create_problem().data["data"]["id"])
        self.assertSuccess(self.client.put(self.url, data=dict(self.data, id=problem.id, tags=["test", "b"])))
        self.assertEqual(set(problem.tags.values_list("name", flat=True)), {"test", "b"})


class ProblemAPITest(ProblemCreateTestBase):
    def setUp(self):
        self.url = self.reverse("problem_api")
        admin = self.create_admin(login=False)
        self.problem = self.add_problem(DEFAULT_PROBLEM_DATA, admin)
        self.create_user("test", "test123")

    def test_get_problem_list(self):
        resp = self.client.get(f"{self.url}?limit=10")
        self.assertSuccess(resp)

    def get_one_problem(self):
        resp = self.client.get(self.url + "?id=" + self.problem._id)
        self.assertSuccess(resp)


class ContestProblemAdminTest(APITestCase):
    def setUp(self):
        self.url = self.reverse("contest_problem_admin_api")
        self.create_admin()
        self.contest = self.client.post(self.reverse("contest_admin_api"), data=DEFAULT_CONTEST_DATA).data["data"]

    def test_create_contest_problem(self):
        data = copy.deepcopy(DEFAULT_PROBLEM_DATA)
        data["contest_id"] = self.contest["id"]
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)
        return resp.data["data"]

    def test_get_contest_problem(self):
        self.test_create_contest_problem()
        contest_id = self.contest["id"]
        resp = self.client.get(self.url + "?contest_id=" + str(contest_id))
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]["results"]), 1)

    def test_get_one_contest_problem(self):
        contest_problem = self.test_create_contest_problem()
        contest_id = self.contest["id"]
        problem_id = contest_problem["id"]
        resp = self.client.get(f"{self.url}?contest_id={contest_id}&id={problem_id}")
        self.assertSuccess(resp)


class ContestProblemTest(ProblemCreateTestBase):
    def setUp(self):
        admin = self.create_admin()
        url = self.reverse("contest_admin_api")
        contest_data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        contest_data["password"] = ""
        contest_data["start_time"] = contest_data["start_time"] + timedelta(hours=1)
        self.contest = self.client.post(url, data=contest_data).data["data"]
        self.problem = self.add_problem(DEFAULT_PROBLEM_DATA, admin)
        self.problem.contest_id = self.contest["id"]
        self.problem.save()
        self.url = self.reverse("contest_problem_api")

    def test_admin_get_contest_problem_list(self):
        contest_id = self.contest["id"]
        resp = self.client.get(self.url + "?contest_id=" + str(contest_id))
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]), 1)

    def test_admin_get_one_contest_problem(self):
        contest_id = self.contest["id"]
        problem_id = self.problem._id
        resp = self.client.get("{}?contest_id={}&problem_id={}".format(self.url, contest_id, problem_id))
        self.assertSuccess(resp)

    def test_regular_user_get_not_started_contest_problem(self):
        self.create_user("test", "test123")
        resp = self.client.get(self.url + "?contest_id=" + str(self.contest["id"]))
        self.assertDictEqual(resp.data, {"error": "error", "data": "Contest has not started yet."})

    def test_reguar_user_get_started_contest_problem(self):
        self.create_user("test", "test123")
        contest = Contest.objects.first()
        contest.start_time = contest.start_time - timedelta(hours=1)
        contest.save()
        resp = self.client.get(self.url + "?contest_id=" + str(self.contest["id"]))
        self.assertSuccess(resp)


class AddProblemFromPublicProblemAPITest(ProblemCreateTestBase):
    def setUp(self):
        admin = self.create_admin()
        url = self.reverse("contest_admin_api")
        contest_data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        contest_data["password"] = ""
        contest_data["start_time"] = contest_data["start_time"] + timedelta(hours=1)
        self.contest = self.client.post(url, data=contest_data).data["data"]
        self.problem = self.add_problem(DEFAULT_PROBLEM_DATA, admin)
        self.url = self.reverse("add_contest_problem_from_public_api")
        self.data = {
            "display_id": "1000",
            "contest_id": self.contest["id"],
            "problem_id": self.problem.id
        }

    def test_add_contest_problem(self):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        self.assertTrue(Problem.objects.all().exists())
        self.assertTrue(Problem.objects.filter(contest_id=self.contest["id"]).exists())

    def test_other_rule_type(self):
        Contest.objects.filter(id=self.contest["id"]).update(rule_type="OI")
        self.assertFailed(self.client.post(self.url, data=self.data), "Invalid rule type")

    def test_only_with_own_problem_and_contest(self):
        self.create_admin("other", "test123")
        self.assertFailed(self.client.post(self.url, data=self.data), "Contest does not exist")
        contest_data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        contest = self.client.post(self.reverse("contest_admin_api"), data=contest_data).data["data"]
        data = dict(self.data, contest_id=contest["id"])
        self.assertFailed(self.client.post(self.url, data=data), "Problem does not exist")
        self.assertEqual(Problem.objects.count(), 1)

    def test_only_publish_own_problem(self):
        self.client.post(self.url, data=self.data)
        problem = Problem.objects.get(contest_id=self.contest["id"])
        Problem.objects.filter(id=problem.id).update(is_public=False)
        self.create_admin("other", "test123")
        resp = self.client.post(self.reverse("make_public_api"), data={"id": problem.id, "display_id": "9"})
        self.assertFailed(resp, "Contest does not exist")


class ImportPermissionTest(APITestCase):
    def test_problem_permission_is_required(self):
        self.create_user("admin", "admin", admin_type="Admin")
        for name in ("import_problem_api", "fps_problem_api"):
            resp = self.client.post(self.reverse(name), data={"file": SimpleUploadedFile("a", b"a")}, format="multipart")
            self.assertEqual(resp.data["error"], "permission-denied")


class ExportAndImportTest(APITestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings_context = self.settings(TEST_CASE_DIR=tmp.name)
        settings_context.enable()
        self.addCleanup(settings_context.disable)
        os.mkdir(os.path.join(tmp.name, "a"))
        for name, content in (("1.in", "1"), ("1.out", "2"), ("info", json.dumps(
                {"spj": False, "test_cases": {"1": {"input_name": "1.in", "output_name": "1.out"}}}))):
            with open(os.path.join(tmp.name, "a", name), "w") as f:
                f.write(content)
        self.create_super_admin()
        self.template = "//PREPEND BEGIN\n//PREPEND END\n\n//TEMPLATE BEGIN\n  x = 1\n//TEMPLATE END\n\n" \
                        "//APPEND BEGIN\n  print(x)\n//APPEND END"
        data = dict(copy.deepcopy(DEFAULT_PROBLEM_DATA), test_case_id="a", template={"Python3": self.template}, title="t" * 200,
                    io_mode={"io_mode": ProblemIOMode.file, "input": "a.in", "output": "a.out"})
        self.problem = self.client.post(self.reverse("problem_admin_api"), data=data).data["data"]

    def export(self):
        with mock.patch("problem.views.admin.delete_files.send_with_options") as delete:
            resp = self.client.get(self.reverse("export_problem_api"), {"problem_id": self.problem["id"]})
        self.addCleanup(os.remove, delete.call_args[1]["args"][0])
        return b"".join(resp.streaming_content)

    def import_file(self, content):
        before = set(glob.glob("/tmp/*.zip"))
        resp = self.client.post(self.reverse("import_problem_api"), {"file": SimpleUploadedFile("a.zip", content)},
                                format="multipart")
        self.assertEqual(set(glob.glob("/tmp/*.zip")), before)
        return resp

    def test_round_trip(self):
        self.assertSuccess(self.import_file(self.export()))
        problem = Problem.objects.exclude(id=self.problem["id"]).get()
        self.assertEqual(problem.io_mode, self.problem["io_mode"])
        self.assertEqual(problem.title, self.problem["title"])
        self.assertEqual(problem._id, self.problem["_id"] + "-2")
        template = parse_problem_template(problem.template["Python3"])
        self.assertEqual({k: v.rstrip("\n") for k, v in template.items()},
                         {"prepend": "", "template": "  x = 1", "append": "  print(x)"})

    def test_error_in_second_problem(self):
        def change(info):
            info["title"] = ""

        def old_version(info):
            del info["io_mode"]

        for function, count in ((change, 1), (old_version, 3)):
            file = io.BytesIO()
            with ZipFile(io.BytesIO(self.export())) as old, ZipFile(file, "w") as new:
                for i in (1, 2):
                    info = json.loads(old.read("1/problem.json"))
                    if i == 2:
                        function(info)
                    new.writestr(f"{i}/problem.json", json.dumps(info))
                    for name in ("1.in", "1.out"):
                        new.writestr(f"{i}/testcase/{name}", old.read(f"1/testcase/{name}"))
            self.assertEqual(self.import_file(file.getvalue()).data["error"] is None, function == old_version)
            # nothing of a file with an error is imported
            self.assertEqual(Problem.objects.count(), count)
        self.assertEqual(Problem.objects.order_by("-id").first().io_mode["io_mode"], ProblemIOMode.standard)

    def test_failed_export_leaves_no_file(self):
        before = set(glob.glob("/tmp/*.zip"))
        Problem.objects.update(test_case_id="b")
        self.assertFailed(self.client.get(self.reverse("export_problem_api"), {"problem_id": self.problem["id"]}))
        self.assertEqual(set(glob.glob("/tmp/*.zip")), before)


class FPSImportTest(APITestCase):
    def import_items(self, *items):
        xml = '<?xml version="1.0" encoding="UTF-8"?><fps version="1.2">%s</fps>' % "".join(
            "<item><title>t</title><description>d</description><input>i</input><output>o</output>"
            "<sample_input>1</sample_input><sample_output>1</sample_output><source>s</source>%s</item>" % item for item in items)
        with tempfile.TemporaryDirectory() as tmp, self.settings(TEST_CASE_DIR=tmp, UPLOAD_DIR=tmp):
            resp = self.client.post(self.reverse("fps_problem_api"), {"file": SimpleUploadedFile("a.xml", xml.encode())},
                                    format="multipart")
            files = {}
            for path in glob.glob(f"{tmp}/*/*"):
                with open(path) as f:
                    files[os.path.basename(path)] = f.read()
        return resp, files

    limits = '<time_limit unit="s">1</time_limit><memory_limit unit="mb">128</memory_limit>'

    def test_problem_without_input(self):
        self.create_super_admin()
        resp, files = self.import_items(self.limits + "<test_input></test_input><test_output>\u4f60\u597d\n</test_output><hint>h</hint>")
        self.assertSuccess(resp)
        self.assertEqual((files["1.in"], files["1.out"]), ("", "\u4f60\u597d\n"))
        info = json.loads(files["info"])["test_cases"]["0"]
        self.assertEqual((info["input_size"], info["output_size"]), (0, 7))
        self.assertEqual(info["stripped_output_md5"], hashlib.md5("\u4f60\u597d".encode()).hexdigest())

    def test_limits(self):
        self.create_super_admin()
        for seconds, kilobytes, expected in (("1.000", 65536, (1000, 64)), ("0.5", 1, (500, 1))):
            resp, _ = self.import_items(f'<time_limit unit="s">{seconds}</time_limit><memory_limit unit="kb">{kilobytes}</memory_limit>'
                                        "<hint>h</hint>")
            self.assertSuccess(resp)
            problem = Problem.objects.order_by("-id").first()
            self.assertEqual((problem.time_limit, problem.memory_limit), expected)

    def test_spj(self):
        self.create_super_admin()
        spj = self.limits + '<spj language="C++">code</spj><hint>h</hint><test_input>1</test_input>'
        resp, files = self.import_items(spj + "<test_output>2</test_output>", spj + "<test_output></test_output>")
        self.assertSuccess(resp)
        # the editor and the export need a name
        self.assertEqual([item.test_case_score[0]["output_name"] for item in Problem.objects.order_by("id")], ["1.out", "-"])

    def test_image_in_hint(self):
        self.create_super_admin()
        resp, _ = self.import_items(self.limits + "<img><src>http://a.test/a.png</src><base64>YQ==</base64></img>"
                                    '<hint>&lt;img src="http://a.test/a.png"&gt;</hint>')
        self.assertSuccess(resp)
        self.assertIn(settings.UPLOAD_PREFIX, Problem.objects.get().hint)

    def test_errors(self):
        self.create_super_admin()
        for item in ('<time_limit unit="h">1</time_limit>', "<", "<time_limit/>", self.limits.replace("128", "99999999")):
            resp, _ = self.import_items(self.limits + "<hint>h</hint>", item)
            self.assertIn("Parse FPS file error", resp.data["data"])
            self.assertEqual(Problem.objects.count(), 0)

    def test_files_are_not_readable_by_others(self):
        self.create_super_admin()
        xml = """<?xml version="1.0" encoding="UTF-8"?><fps version="1.2"><item><title>t</title>
            <time_limit unit="s">1</time_limit><memory_limit unit="mb">128</memory_limit><description>d</description>
            <input>i</input><output>o</output><sample_input>1</sample_input><sample_output>1</sample_output>
            <test_input>1</test_input><test_output>secret</test_output><hint>h</hint><source>s</source></item></fps>"""
        with tempfile.TemporaryDirectory() as tmp, self.settings(TEST_CASE_DIR=tmp):
            file = SimpleUploadedFile("fps.xml", xml.encode())
            self.assertSuccess(self.client.post(self.reverse("fps_problem_api"), data={"file": file}, format="multipart"))
            modes = {name: os.stat(os.path.join(root, name)).st_mode & 0o777
                     for root, dirs, files in os.walk(tmp) for name in dirs + files}
        self.assertEqual(sorted(modes.values()), [0o640, 0o640, 0o640, 0o710])


class ParseProblemTemplateTest(APITestCase):
    def test_parse(self):
        template_str = """
//PREPEND BEGIN
aaa
//PREPEND END

//TEMPLATE BEGIN
bbb
//TEMPLATE END

//APPEND BEGIN
ccc
//APPEND END
"""

        ret = parse_problem_template(template_str)
        self.assertEqual(ret["prepend"], "aaa\n")
        self.assertEqual(ret["template"], "bbb\n")
        self.assertEqual(ret["append"], "ccc\n")

    def test_parse1(self):
        template_str = """
//PREPEND BEGIN
aaa
//PREPEND END

//APPEND BEGIN
ccc
//APPEND END
//APPEND BEGIN
ddd
//APPEND END
"""

        ret = parse_problem_template(template_str)
        self.assertEqual(ret["prepend"], "aaa\n")
        self.assertEqual(ret["template"], "")
        self.assertEqual(ret["append"], "ccc\n")


class DisplayIDMigrationTest(TransactionTestCase):
    def migrate(self, name):
        executor = MigrationExecutor(connection)
        executor.migrate([("problem", name)])
        return executor.loader.project_state([("problem", name)]).apps

    def test_duplicates_are_renamed(self):
        self.addCleanup(self.migrate, "0017_unique_public_display_id")
        apps = self.migrate("0016_json_field")
        user = User.objects.create(username="u")
        contest = Contest.objects.create(
            title="c", description="d", real_time_rank=True, rule_type="ACM", created_by=user,
            start_time=timezone.now(), end_time=timezone.now())
        old = apps.get_model("problem", "Problem")
        for display_id, item in (("A", None), ("A", None), ("A-2", None), ("A", None), ("A", contest.id)):
            old.objects.create(_id=display_id, contest_id=item, title="t", description="d", input_description="i",
                               output_description="o", samples=[], test_case_id="a", test_case_score=[], languages=[],
                               template={}, created_by_id=user.id, time_limit=1, memory_limit=1, rule_type="ACM")
        with mock.patch("builtins.print"):
            new = self.migrate("0017_unique_public_display_id").get_model("problem", "Problem")
        self.assertEqual(list(new.objects.order_by("id").values_list("_id", flat=True)), ["A", "A-3", "A-2", "A-4", "A"])


class ProblemListTest(APITestCase):
    def setUp(self):
        self.admin = self.create_super_admin(login=True)
        self.user = self.create_user("alice", "password", login=False)
        self.p1 = self.create_public_problem("A", "First", "ACM")
        self.p2 = self.create_public_problem("B", "Second", "OI")
        self.p3 = self.create_public_problem("C", "Hidden", "ACM", visible=False)
        contest = Contest.objects.create(title="c", description="d", real_time_rank=True,
                                         rule_type="ACM", created_by=self.admin,
                                         start_time=timezone.now(), end_time=timezone.now())
        self.contest_problem = Problem.objects.create(
            _id="D", contest=contest, title="Contest", description="d", input_description="i",
            output_description="o", samples=[], test_case_id="a", test_case_score=[], languages=[],
            template={}, created_by=self.admin, time_limit=1, memory_limit=1, rule_type="ACM")

    def create_public_problem(self, display_id, title, rule_type, visible=True):
        return Problem.objects.create(
            _id=display_id, title=title, description="d", input_description="i", output_description="o",
            samples=[], test_case_id="a", test_case_score=[], languages=[], template={},
            created_by=self.admin, time_limit=1, memory_limit=1, rule_type=rule_type, visible=visible)

    def create_folder(self, name="Fundamentals", visible=True):
        resp = self.client.post(self.reverse("problem_list_folder_admin_api"),
                                data={"name": name, "description": "desc", "order": 1})
        self.assertSuccess(resp)
        return resp.data["data"]["id"]

    def create_list(self, title="Week 1", folder_id=None, visible=True):
        resp = self.client.post(self.reverse("problem_list_admin_api"),
                                data={"title": title, "description": "desc", "folder_id": folder_id})
        self.assertSuccess(resp)
        if not visible:
            data = resp.data["data"]
            self.client.put(self.reverse("problem_list_admin_api"),
                            data={"id": data["id"], "title": title, "description": "desc",
                                  "folder_id": folder_id, "visible": False})
        return resp.data["data"]["id"]

    def add_problems(self, list_id, problem_ids):
        return self.client.post(self.reverse("problem_list_problem_admin_api"),
                                data={"problem_list_id": list_id, "problem_ids": problem_ids})

    def test_folder_and_list_admin(self):
        folder_id = self.create_folder()
        resp = self.client.get(self.reverse("problem_list_folder_admin_api"))
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]), 1)

        resp = self.client.put(self.reverse("problem_list_folder_admin_api"),
                               data={"id": folder_id, "name": "Basics", "description": "new",
                                     "visible": False, "order": 2})
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["name"], "Basics")
        self.assertFalse(resp.data["data"]["visible"])

        list_id = self.create_list(folder_id=folder_id)
        resp = self.client.get(self.reverse("problem_list_admin_api"), data={"id": list_id})
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["folder"], folder_id)
        self.assertEqual(resp.data["data"]["folder_name"], "Basics")

        # Visibility switch and folder reassignment
        resp = self.client.put(self.reverse("problem_list_admin_api"),
                               data={"id": list_id, "title": "Week 2", "description": "",
                                     "folder_id": None, "visible": False})
        self.assertSuccess(resp)
        self.assertIsNone(resp.data["data"]["folder"])
        self.assertFalse(resp.data["data"]["visible"])

        self.assertSuccess(self.client.delete(self.reverse("problem_list_admin_api") + f"?id={list_id}"))
        self.assertSuccess(self.client.delete(self.reverse("problem_list_folder_admin_api") + f"?id={folder_id}"))
        self.assertEqual(self.client.get(self.reverse("problem_list_folder_admin_api")).data["data"], [])

    def test_admin_problem_selection(self):
        list_id = self.create_list()
        self.assertSuccess(self.add_problems(list_id, [self.p1.id, self.p2.id, self.p1.id]))
        resp = self.client.get(self.reverse("problem_list_admin_api"), data={"id": list_id})
        self.assertEqual([p["id"] for p in resp.data["data"]["problems"]], [self.p1.id, self.p2.id])

        # Hidden and contest problems cannot be added
        self.assertFailed(self.add_problems(list_id, [self.p3.id]),
                          "Some problems do not exist or are not public")
        self.assertFailed(self.add_problems(list_id, [self.contest_problem.id]),
                          "Some problems do not exist or are not public")

        # Replace / reorder and remove
        self.assertSuccess(self.client.put(self.reverse("problem_list_problem_admin_api"),
                                           data={"problem_list_id": list_id,
                                                 "problem_ids": [self.p2.id, self.p1.id]}))
        resp = self.client.get(self.reverse("problem_list_admin_api"), data={"id": list_id})
        self.assertEqual([p["id"] for p in resp.data["data"]["problems"]], [self.p2.id, self.p1.id])
        self.assertSuccess(self.client.delete(self.reverse("problem_list_problem_admin_api")
                                             + f"?problem_list_id={list_id}&problem_id={self.p2.id}"))
        resp = self.client.get(self.reverse("problem_list_admin_api"), data={"id": list_id})
        self.assertEqual([p["id"] for p in resp.data["data"]["problems"]], [self.p1.id])

    def test_oj_folders_visibility_and_progress(self):
        folder = self.create_folder()
        hidden_folder = self.create_folder("Hidden")
        self.client.put(self.reverse("problem_list_folder_admin_api"),
                        data={"id": hidden_folder, "name": "Hidden", "description": "",
                              "visible": False, "order": 2})
        visible_list = self.create_list("Visible", folder_id=folder)
        hidden_list = self.create_list("Hidden list", folder_id=hidden_folder, visible=False)
        orphan = self.create_list("Uncategorized")
        self.assertSuccess(self.add_problems(visible_list, [self.p1.id, self.p2.id]))
        self.assertSuccess(self.add_problems(orphan, [self.p2.id]))
        # Even if hidden/contest problems were left in a list, the public API must not expose them
        from .models import ProblemListProblem
        ProblemListProblem.objects.create(problem_list_id=visible_list, problem=self.p3, order=3)
        ProblemListProblem.objects.create(problem_list_id=visible_list, problem=self.contest_problem, order=4)

        self.client.login(username="alice", password="password")
        profile = self.user.userprofile
        profile.acm_problems_status = {"problems": {str(self.p1.id): {"status": 0, "_id": "A"},
                                                   str(self.p2.id): {"status": 1, "_id": "B"}}}
        profile.save()

        resp = self.client.get(self.reverse("problem_list_api"))
        self.assertSuccess(resp)
        folders = resp.data["data"]["results"]
        self.assertEqual([f["id"] for f in folders], [folder])
        self.assertEqual(len(folders[0]["lists"]), 1)
        item = folders[0]["lists"][0]
        self.assertEqual((item["total"], item["solved"], item["attempted"]), (2, 1, 2))
        self.assertEqual([x["title"] for x in resp.data["data"]["uncategorized"]], ["Uncategorized"])
        self.assertEqual(resp.data["data"]["uncategorized"][0]["solved"], 0)
        self.assertNotIn(hidden_list, [x["id"] for f in folders for x in f["lists"]])

        resp = self.client.get(self.reverse("problem_list_api"), data={"id": visible_list})
        self.assertSuccess(resp)
        self.assertEqual([p["id"] for p in resp.data["data"]["problems"]], [self.p1.id, self.p2.id])
        self.assertTrue(resp.data["data"]["problems"][0]["solved"])
        self.assertEqual(resp.data["data"]["problems"][0]["my_status"], 0)
        self.assertFalse(resp.data["data"]["problems"][1]["solved"])
        self.assertEqual(resp.data["data"]["problems"][1]["my_status"], 1)
        self.assertEqual((resp.data["data"]["total"], resp.data["data"]["solved"]), (2, 1))

        # Hidden list/folder detail is not accessible
        self.assertFailed(self.client.get(self.reverse("problem_list_api"), data={"id": hidden_list}),
                          "Problem list does not exist")

    def test_anonymous_progress_is_zero(self):
        folder = self.create_folder()
        list_id = self.create_list(folder_id=folder)
        self.assertSuccess(self.add_problems(list_id, [self.p1.id]))
        resp = self.client.get(self.reverse("problem_list_api"))
        self.assertSuccess(resp)
        item = resp.data["data"]["results"][0]["lists"][0]
        self.assertEqual((item["total"], item["solved"], item["attempted"]), (1, 0, 0))

    def test_problem_list_permissions(self):
        folder_id = self.create_folder()
        list_id = self.create_list(folder_id=folder_id)
        self.client.login(username="alice", password="password")
        self.assertFailed(self.client.get(self.reverse("problem_list_admin_api")), "Please login in first")
        self.assertFailed(self.client.post(self.reverse("problem_list_folder_admin_api"), data={"name": "x"}),
                          "Please login in first")

        self.create_user("padmin", "password", admin_type=AdminType.ADMIN,
                         problem_permission=ProblemPermission.OWN, login=True)
        self.assertFailed(self.client.post(self.reverse("problem_list_folder_admin_api"), data={"name": "x"}),
                          "Permission denied")
        self.assertFailed(self.client.put(self.reverse("problem_list_admin_api"),
                                          data={"id": list_id, "title": "x", "description": "",
                                                "folder_id": None, "visible": True}),
                          "Permission denied")
        own_list = self.client.post(self.reverse("problem_list_admin_api"),
                                    data={"title": "Own", "description": "", "folder_id": None})
        self.assertSuccess(own_list)
