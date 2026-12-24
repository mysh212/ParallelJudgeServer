from django.core.management.base import BaseCommand
from django.db.models import Q

from account.models import AdminType, ProblemPermission, User, UserProfile
from utils.shortcuts import rand_str


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--username", type=str)
        parser.add_argument("--password", type=str)
        parser.add_argument("--action", type=str)

    def handle(self, *args, **options):
        username = options["username"]
        password = options["password"]
        action = options["action"]

        generated = action == "create_super_admin" and not password
        if generated:
            password = rand_str(16)

        if not(username and password and action):
            self.stdout.write(self.style.ERROR("Invalid args"))
            exit(1)

        if action == "create_super_admin":
            # The first user may have been deleted or renamed. This runs at every start of the container.
            if User.objects.filter(Q(id=1) | Q(admin_type=AdminType.SUPER_ADMIN) | Q(username=username)).exists():
                self.stdout.write(self.style.SUCCESS(f"User {username} exists, operation ignored"))
                exit()

            user = User.objects.create(username=username, admin_type=AdminType.SUPER_ADMIN,
                                       problem_permission=ProblemPermission.ALL)
            user.set_password(password)
            user.save()
            UserProfile.objects.create(user=user)

            self.stdout.write(self.style.SUCCESS("User created"))
            if generated:
                self.stdout.write(self.style.WARNING(f"The password of {username} is {password} (change it after the first login)"))
        elif action == "reset":
            try:
                user = User.objects.get(username=username)
                user.set_password(password)
                user.save()
                self.stdout.write(self.style.SUCCESS("Password is rested"))
            except User.DoesNotExist:
                self.stdout.write(self.style.ERROR(f"User {username} doesnot exist, operation ignored"))
                exit(1)
        else:
            raise ValueError("Invalid action")
