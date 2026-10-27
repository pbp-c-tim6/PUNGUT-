from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class Streak(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="streak",
    )
    current_streak = models.PositiveIntegerField(default=0)
    longest_streak = models.PositiveIntegerField(default=0)
    last_activity_date = models.DateField(null=True, blank=True)

    def record_activity(self, activity_date=None):
        activity_date = activity_date or timezone.localdate()

        if self.last_activity_date and activity_date <= self.last_activity_date:
            return self

        if self.last_activity_date == activity_date - timedelta(days=1):
            self.current_streak += 1
        else:
            self.current_streak = 1

        self.longest_streak = max(self.current_streak, self.longest_streak)
        self.last_activity_date = activity_date
        self.save(
            update_fields=["current_streak", "longest_streak", "last_activity_date"]
        )
        return self
        
class Notification(models.Model):
    CATEGORY_CHOICES = [
        ("event", "Event"),
        ("report", "Laporan"),
        ("community", "Komunitas"),
        ("system", "Sistem"),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES, default="system")
    title = models.CharField(max_length=120)
    message = models.CharField(max_length=255, blank=True)
    url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"{self.title} untuk {self.recipient}"
