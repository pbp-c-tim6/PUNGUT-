from django.db import migrations, models
import apps.accounts.models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0007_remove_usersettings_preferred_category_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="banner",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="banners/",
                validators=[apps.accounts.models.validate_banner],
            ),
        ),
    ]
