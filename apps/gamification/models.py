from django.conf import settings
from django.db import models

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
    follow_request = models.ForeignKey(
        "accounts.FollowRequest",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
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
