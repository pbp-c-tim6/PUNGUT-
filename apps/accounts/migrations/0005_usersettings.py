from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_alter_user_profile_picture"),
    ]

    operations = [
        migrations.CreateModel(
            name="UserSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("notify_new_followers", models.BooleanField(default=True)),
                ("notify_comments", models.BooleanField(default=True)),
                ("notify_event_activity", models.BooleanField(default=True)),
                ("notify_activity_reviews", models.BooleanField(default=True)),
                ("notify_report_reviews", models.BooleanField(default=True)),
                ("notify_event_reminders", models.BooleanField(default=True)),
                ("profile_public", models.BooleanField(default=True)),
                ("activities_public", models.BooleanField(default=True)),
                ("show_on_leaderboard", models.BooleanField(default=True)),
                (
                    "preferred_category",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("", "Semua kategori"),
                            ("beach", "Pantai"),
                            ("river", "Sungai"),
                            ("park", "Taman kota"),
                            ("forest", "Hutan"),
                            ("other", "Lainnya"),
                        ],
                        default="",
                        max_length=20,
                    ),
                ),
                (
                    "preferred_radius_km",
                    models.PositiveIntegerField(
                        choices=[(5, "5 km"), (10, "10 km"), (25, "25 km"), (50, "50 km")],
                        default=10,
                    ),
                ),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=models.deletion.CASCADE,
                        related_name="user_settings",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
    ]
