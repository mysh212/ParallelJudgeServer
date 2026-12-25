from django.db import migrations, models


def rename_duplicates(apps, schema_editor):
    # The page of such a problem did not work at all. The oldest one keeps its display ID.
    Problem = apps.get_model("problem", "Problem")
    problems = Problem.objects.filter(contest__isnull=True)
    used = set(problems.values_list("_id", flat=True))
    seen = set()
    for id, display_id in problems.order_by("create_time", "id").values_list("id", "_id"):
        if display_id in seen:
            number = 2
            while f"{display_id}-{number}" in used:
                number += 1
            new_id = f"{display_id}-{number}"
            used.add(new_id)
            Problem.objects.filter(id=id).update(_id=new_id)
            print(f"\n  Two public problems had the display ID {display_id}, problem {id} is now {new_id}", end="")
        seen.add(display_id)


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0016_json_field"),
    ]

    operations = [
        migrations.RunPython(rename_duplicates, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="problem",
            constraint=models.UniqueConstraint(condition=models.Q(("contest__isnull", True)), fields=("_id",),
                                               name="unique_public_display_id"),
        ),
    ]
