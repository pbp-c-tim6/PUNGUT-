from django.db import models
from django.conf import settings

class ActivityLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activities')
    title = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=255, blank=True, default='Greenway Trail')
    duration_minutes = models.PositiveIntegerField(help_text="Durasi dalam menit")
    photo = models.URLField(max_length=500, blank=True, null=True, help_text="URL foto kegiatan clean-up")
    views_count = models.PositiveIntegerField(default=0, help_text="Jumlah kali aktivitas dilihat")
    waste_collected = models.FloatField(default=0.0, help_text="Sampah terkumpul (kg)")
    volunteers_count = models.PositiveIntegerField(default=1, help_text="Jumlah relawan")
    distance_covered = models.FloatField(default=0.0, help_text="Jangkauan area (km)")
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
    # Relasi rekursif ke dirinya sendiri untuk balasan/nested reply
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    # Relasi many-to-many untuk suka pada komentar
    likes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='liked_comments', blank=True)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        title_display = self.activity.title if self.activity.title else "Activity"
        return f"Comment by {self.user.username} on {title_display} (id:{self.activity.id})"
