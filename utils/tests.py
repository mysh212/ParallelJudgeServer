import logging
import os
import smtplib
import socket
import subprocess
import sys
import tempfile
from configparser import ConfigParser
from io import BytesIO, StringIO
from unittest import mock

import sentry_sdk

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from PIL import Image
from sentry_sdk.transport import Transport

from account.models import AdminType, User
from options.options import SysOptions
from utils.api.tests import APIClient, APITestCase
from utils.images import image_suffix
from utils.sentry import init_sentry
from utils.shortcuts import send_email
from utils.xss_filter import XSSHtml


class UploadFileTest(APITestCase):
    def upload(self, name):
        with tempfile.TemporaryDirectory() as tmp, self.settings(UPLOAD_DIR=tmp):
            file = SimpleUploadedFile(name, b"content")
            resp = self.client.post(self.reverse("upload_file"), data={"file": file}, format="multipart")
            return resp.json()["success"], len(os.listdir(tmp))

    def test_pages_are_not_allowed(self):
        self.create_admin()
        for name in ("a.html", "a.HTML", "a.svg", "a.xhtml", "a.xml", "a", "a.pdf.htm"):
            with self.subTest(name=name):
                self.assertEqual(self.upload(name), (False, 0))
        for name in ("a.pdf", "a.zip", "a.PNG"):
            with self.subTest(name=name):
                self.assertEqual(self.upload(name), (True, 1))

    def test_image(self):
        self.create_admin()
        content = BytesIO()
        Image.new("RGB", (4, 4)).save(content, "JPEG")
        for data, expected in ((b"<html></html>", None), (b"\x89PNG\r\n\x1a\n<html>", None), (content.getvalue(), ".jpg")):
            with tempfile.TemporaryDirectory() as tmp, self.settings(UPLOAD_DIR=tmp):
                resp = self.client.post(self.reverse("upload_image"), format="multipart",
                                        data={"image": SimpleUploadedFile("a.png", data)}).json()
                self.assertEqual(resp["success"], bool(expected))
                self.assertEqual([os.path.splitext(name)[1] for name in os.listdir(tmp)], [expected] if expected else [])


class ImageSuffixTest(SimpleTestCase):
    def test_formats(self):
        for image_format, suffix in (("PNG", ".png"), ("GIF", ".gif"), ("BMP", ".bmp"), ("JPEG", ".jpg"), ("WEBP", None)):
            with self.subTest(image_format=image_format):
                file = BytesIO()
                Image.new("RGB", (4, 4)).save(file, image_format)
                self.assertEqual(image_suffix(file), suffix)
                self.assertEqual(file.tell(), 0)

    def test_mpo(self):
        file = BytesIO()
        image = Image.new("RGB", (4, 4))
        image.save(file, "MPO", save_all=True, append_images=[image.copy()])
        self.assertEqual(image_suffix(file), ".jpg")

    def test_huge_image(self):
        file = BytesIO()
        Image.new("1", (10000, 10000)).save(file, "PNG")
        self.assertIsNone(image_suffix(file))


class CSRFTest(APITestCase):
    def setUp(self):
        self.create_user("test", "test123", login=False)
        SysOptions.website_base_url = "https://Public.test:8443/"
        # otherwise other tests see the cached value
        self.addCleanup(setattr, SysOptions, "website_base_url", "http://127.0.0.1")
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.get(self.reverse("user_profile_api"))
        self.token = self.client.cookies["csrftoken"].value

    def login(self, token=None, **headers):
        return self.client.post(self.reverse("user_login_api"), data={"username": "test", "password": "test123"},
                                HTTP_X_CSRFTOKEN=token or self.token, **headers).status_code

    def test_origin(self):
        for origin in ("http://testserver", "https://testserver", "https://public.test:8443"):
            with self.subTest(origin=origin):
                self.assertEqual(self.login(HTTP_ORIGIN=origin), 200)
                self.token = self.client.cookies["csrftoken"].value
        for origin in ("https://evil.test", "http://testserver:81", "http://public.test:8443", "https://testserver.evil.test",
                       "null", ""):
            with self.subTest(origin=origin):
                self.assertEqual(self.login(HTTP_ORIGIN=origin), 403)

    def test_without_origin(self):
        self.assertEqual(self.login(), 200)

    def test_token_is_still_required(self):
        self.assertEqual(self.login(token="a" * 32, HTTP_ORIGIN="https://testserver"), 403)

    @override_settings(CSRF_TRUSTED_ORIGINS=["https://other.test"])
    def test_trusted_origins(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.get(self.reverse("user_profile_api"))
        self.assertEqual(self.login(token=self.client.cookies["csrftoken"].value, HTTP_ORIGIN="https://other.test"), 200)


class SentryTest(APITestCase):
    def test_no_private_data(self):
        events = []

        class ListTransport(Transport):
            def capture_envelope(self, envelope):
                events.append(envelope.serialize().decode())

        init_sentry("https://public@sentry.test/1", transport=ListTransport)
        self.addCleanup(sentry_sdk.init)
        logging.getLogger("dramatiq").warning("secret-breadcrumb")
        password = "secret-password"
        with mock.patch("account.views.oj.auth.authenticate", side_effect=RuntimeError("broken")):
            self.client.post(self.reverse("user_login_api") + "?key=secret-query", HTTP_X_TEST="secret-header",
                             data={"username": "secret-name", "password": password})
        sentry_sdk.flush()
        self.assertEqual(len(events), 1)
        self.assertIn("broken", events[0])
        self.assertIn("account/views/oj.py", events[0])
        for item in ("secret-", "context_line", "pre_context", "vars", "sys.argv", "auth.authenticate("):
            self.assertNotIn(item, events[0])


class XSSFilterTest(APITestCase):
    def test_embed(self):
        with XSSHtml() as parser:
            self.assertEqual(parser.clean('<p>a</p><embed src="/public/upload/x.html">'), "<p>a</p>")

    def test_attribute_without_value(self):
        with XSSHtml() as parser:
            self.assertEqual(parser.clean('<img src="/a.png" alt>'), '<img src="/a.png" alt="" />')


class InitUserTest(APITestCase):
    def init(self, password):
        out = StringIO()
        with mock.patch("utils.management.commands.inituser.User.objects.filter") as existing:
            existing.return_value.exists.return_value = False
            call_command("inituser", username="root", password=password, action="create_super_admin", stdout=out)
        return User.objects.get(username="root"), out.getvalue()

    def test_random_password(self):
        user, output = self.init("")
        self.assertFalse(user.check_password("rootroot"))
        password = output.split("The password of root is ")[1].split()[0]
        self.assertTrue(user.check_password(password))

    def test_given_password(self):
        user, output = self.init("chosen password")
        self.assertTrue(user.check_password("chosen password"))
        self.assertNotIn("chosen", output)

    def test_existing_super_admin(self):
        # the first user was deleted, there must not be a new account with a known name
        User.objects.create(id=1000, username="teacher", admin_type=AdminType.SUPER_ADMIN)
        out = StringIO()
        with self.assertRaises(SystemExit) as context:
            call_command("inituser", username="root", password="", action="create_super_admin", stdout=out)
        self.assertIsNone(context.exception.code)
        self.assertEqual(User.objects.filter(admin_type=AdminType.SUPER_ADMIN).count(), 1)
        self.assertIn("ignored", out.getvalue())


class DeployTest(SimpleTestCase):
    def test_dramatiq_can_delete_files_of_gunicorn(self):
        config = ConfigParser(interpolation=None)
        config.read("deploy/supervisord.conf")
        self.assertIn(f"--user {config['program:dramatiq']['user']} ", config["program:gunicorn"]["command"])

    def test_health_check(self):
        # nothing listens there
        with socket.create_server(("127.0.0.1", 0)) as server:
            port = server.getsockname()[1]
        with open("deploy/health_check.py") as f:
            code = f.read().replace("9005", str(port))
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stderr), (1, ""))
        self.assertIn("refused", result.stdout)


class SendEmailTest(SimpleTestCase):
    def test_timeout(self):
        # accepts connections, but never answers
        with socket.create_server(("127.0.0.1", 0)) as server, mock.patch("utils.shortcuts.SMTP_TIMEOUT", 0.2):
            config = {"server": "127.0.0.1", "port": server.getsockname()[1], "email": "a@b.test", "password": "p", "tls": False}
            with self.assertRaises(smtplib.SMTPServerDisconnected):
                send_email(config, "oj", "b@b.test", "b", "subject", "content")
