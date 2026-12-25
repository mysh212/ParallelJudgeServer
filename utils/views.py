import os
from django.conf import settings
from account.serializers import ImageUploadForm, FileUploadForm
from utils.shortcuts import rand_str
from utils.api import CSRFExemptAPIView
from utils.images import image_suffix
import logging

logger = logging.getLogger(__name__)

IMAGE_SUFFIXES = (".gif", ".jpg", ".jpeg", ".bmp", ".png")
# browsers must not run any of these as a page of this site, like they do with .html or .svg
ALLOWED_FILE_SUFFIXES = IMAGE_SUFFIXES + (
    ".webp", ".pdf", ".txt", ".md", ".csv", ".zip", ".7z", ".rar", ".gz", ".tar", ".doc", ".docx", ".xls", ".xlsx",
    ".ppt", ".pptx", ".odt", ".ods", ".odp", ".in", ".out", ".ans", ".c", ".cpp", ".h", ".java", ".py", ".go",
    ".mp3", ".mp4")


class SimditorImageUploadAPIView(CSRFExemptAPIView):
    request_parsers = ()

    def post(self, request):
        form = ImageUploadForm(request.POST, request.FILES)
        if form.is_valid():
            img = form.cleaned_data["image"]
        else:
            return self.response({
                "success": False,
                "msg": "Upload failed",
                "file_path": ""})

        suffix = os.path.splitext(img.name)[-1].lower()
        if suffix not in IMAGE_SUFFIXES:
            return self.response({
                "success": False,
                "msg": "Unsupported file format",
                "file_path": ""})
        # the content decides, not the name
        suffix = image_suffix(img)
        if not suffix:
            return self.response({
                "success": False,
                "msg": "Invalid file content",
                "file_path": ""})
        img_name = rand_str(10) + suffix
        try:
            with open(os.path.join(settings.UPLOAD_DIR, img_name), "wb") as imgFile:
                for chunk in img.chunks():
                    imgFile.write(chunk)
        except IOError as e:
            logger.error(e)
            return self.response({
                "success": False,
                "msg": "Upload Error",
                "file_path": ""})
        return self.response({
            "success": True,
            "msg": "Success",
            "file_path": f"{settings.UPLOAD_PREFIX}/{img_name}"})


class SimditorFileUploadAPIView(CSRFExemptAPIView):
    request_parsers = ()

    def post(self, request):
        form = FileUploadForm(request.POST, request.FILES)
        if form.is_valid():
            file = form.cleaned_data["file"]
        else:
            return self.response({
                "success": False,
                "msg": "Upload failed"
            })

        suffix = os.path.splitext(file.name)[-1].lower()
        if suffix not in ALLOWED_FILE_SUFFIXES:
            return self.response({
                "success": False,
                "msg": "Unsupported file format"
            })
        file_name = rand_str(10) + suffix
        try:
            with open(os.path.join(settings.UPLOAD_DIR, file_name), "wb") as f:
                for chunk in file.chunks():
                    f.write(chunk)
        except IOError as e:
            logger.error(e)
            return self.response({
                "success": False,
                "msg": "Upload Error"})
        return self.response({
            "success": True,
            "msg": "Success",
            "file_path": f"{settings.UPLOAD_PREFIX}/{file_name}",
            "file_name": file.name})
