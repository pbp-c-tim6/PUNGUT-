from django.db import migrations, models
import apps.accounts.models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_follow_user_following"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="profile_picture",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="profiles/",
                validators=[apps.accounts.models.validate_profile_picture],
            ),
        ),
    ]
