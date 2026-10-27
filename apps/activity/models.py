from django.db import models
from django.conf import settings


class ActivityLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activities')
    event = models.ForeignKey(
        'events.Event',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
        help_text="Event terkait dengan aktivitas ini (opsional)",
    )
    title = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    duration_minutes = models.PositiveIntegerField(help_text="Durasi dalam menit")
    photo = models.URLField(max_length=500, blank=True, null=True, help_text="URL foto kegiatan clean-up")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} - {self.duration_minutes} mins ({self.created_at.strftime('%Y-%m-%d')})"

class Follow(models.Model):
    follower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='following_set')
    following = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='followers_set')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('follower', 'following')

    def __str__(self):
        return f"{self.follower.username} started following {self.following.username}!"

class Like(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activity_likes')
    activity = models.ForeignKey(ActivityLog, on_delete=models.CASCADE, related_name='likes')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'activity')

    def __str__(self):
        title_display = self.activity.title if self.activity.title else "Activity"
        return f"{self.user.username} likes {title_display} (id:{self.activity.id})"


class Comment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activity_comments')
    activity = models.ForeignKey(ActivityLog, on_delete=models.CASCADE, related_name='comments')
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        title_display = self.activity.title if self.activity.title else "Activity"
        return f"Comment by {self.user.username} on {title_display} (id:{self.activity.id})"
