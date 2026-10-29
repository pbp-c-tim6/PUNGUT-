from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0005_usersettings"),
    ]

    operations = [
        migrations.AddField(
            model_name="usersettings",
            name="is_private",
            field=models.BooleanField(default=False),
        ),
    ]
