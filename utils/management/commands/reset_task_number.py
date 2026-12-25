from django.core.management.base import BaseCommand

from conf.models import JudgeServer


class Command(BaseCommand):
    help = "Frees the places on the judge servers that belong to killed workers, run it before the workers start"

    def handle(self, *args, **options):
        JudgeServer.objects.update(task_number=0)
