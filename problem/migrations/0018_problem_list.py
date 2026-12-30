from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("problem", "0017_unique_public_display_id"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProblemListFolder",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=128)),
                ("description", models.TextField(blank=True, default="")),
                ("visible", models.BooleanField(default=True)),
                ("order", models.PositiveIntegerField(default=0)),
                ("create_time", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "problem_list_folder",
                "ordering": ("order", "id"),
            },
        ),
        migrations.CreateModel(
            name="ProblemList",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=128)),
                ("description", models.TextField(blank=True, default="")),
                ("visible", models.BooleanField(default=True)),
                ("create_time", models.DateTimeField(auto_now_add=True)),
                ("last_update_time", models.DateTimeField(null=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                 to=settings.AUTH_USER_MODEL)),
                ("folder", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                             related_name="problem_lists", to="problem.problemlistfolder")),
            ],
            options={
                "db_table": "problem_list",
                "ordering": ("create_time", "id"),
            },
        ),
        migrations.CreateModel(
            name="ProblemListProblem",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("order", models.PositiveIntegerField(default=0)),
                ("problem", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="problem.problem")),
                ("problem_list", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   to="problem.problemlist")),
            ],
            options={
                "db_table": "problem_list_problem",
                "ordering": ("order", "id"),
                "unique_together": {("problem_list", "problem")},
            },
        ),
        migrations.AddField(
            model_name="problemlist",
            name="problems",
            field=models.ManyToManyField(related_name="problem_lists", through="problem.ProblemListProblem",
                                         to="problem.problem"),
        ),
    ]
