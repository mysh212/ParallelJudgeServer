from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0013_json_field'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='oidc_sub',
            field=models.TextField(db_index=True, null=True),
        ),
    ]
