from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from pathlib import Path


def validate_profile_picture(upload):
    if upload.size > 5 * 1024 * 1024:
        raise ValidationError("Foto profil maksimal berukuran 5 MB.")

    extension = Path(upload.name).suffix.lower()
    position = upload.tell() if hasattr(upload, "tell") else None
    header = upload.read(8)
    if hasattr(upload, "seek"):
        upload.seek(position or 0)

    valid = (
        extension in {".jpg", ".jpeg"} and header.startswith(b"\xff\xd8\xff")
    ) or (
        extension == ".png" and header.startswith(b"\x89PNG\r\n\x1a\n")
    )
    if not valid:
        raise ValidationError("Pilih foto profil JPG atau PNG yang valid.")


def validate_banner(upload):
    if upload.size > 5 * 1024 * 1024:
        raise ValidationError("Banner maksimal berukuran 5 MB.")

    extension = Path(upload.name).suffix.lower()
    position = upload.tell() if hasattr(upload, "tell") else None
    header = upload.read(8)
    if hasattr(upload, "seek"):
        upload.seek(position or 0)

    valid = (
        extension in {".jpg", ".jpeg"} and header.startswith(b"\xff\xd8\xff")
    ) or (
        extension == ".png" and header.startswith(b"\x89PNG\r\n\x1a\n")
    )
    if not valid:
        raise ValidationError("Pilih banner JPG atau PNG yang valid.")


class User(AbstractUser):
    """
    Custom user model for the cleanup platform.

    AbstractUser gives us Django's built-in:
    - username
    - password
    - email
    - first_name
    - last_name
    - is_staff
    - is_active
    - etc.
    """

    display_name = models.CharField(
        max_length=100,
        blank=True
    )

    bio = models.TextField(
        blank=True
    )

    profile_picture = models.FileField(
        upload_to="profiles/",
        blank=True,
        null=True,
        validators=[validate_profile_picture],
    )

    banner = models.FileField(
        upload_to="banners/",
        blank=True,
        null=True,
        validators=[validate_banner],
    )

    neighborhood = models.CharField( #please change name and logic later
        max_length=150,
        blank=True
    )

    website = models.URLField(
        blank=True
    )

    following = models.ManyToManyField(
        'self',
        through='Follow',
        through_fields=('follower', 'following'),  # ← source, target
        symmetrical=False,
        related_name='followers',
        blank=True,
    )

    def follow(self, user):
        """Follow another user."""
        if user != self:
            Follow.objects.get_or_create(follower=self, following=user)

    def __str__(self):
        return self.username


class UserSettings(models.Model):

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="user_settings",
    )
    notify_new_followers = models.BooleanField(default=True)
    notify_comments = models.BooleanField(default=True)
    notify_event_activity = models.BooleanField(default=True)
    notify_activity_reviews = models.BooleanField(default=True)
    notify_report_reviews = models.BooleanField(default=True)
    notify_event_reminders = models.BooleanField(default=True)
    is_private = models.BooleanField(default=False)
    # Kept for migration compatibility; leaderboard visibility is intentionally
    # independent from account privacy.
    profile_public = models.BooleanField(default=True)
    activities_public = models.BooleanField(default=True)
    show_on_leaderboard = models.BooleanField(default=True)
    
    def __str__(self):
        return f"Settings for {self.user.username}"


def user_preference_enabled(user, preference):
    settings = UserSettings.objects.filter(user_id=user.pk).values(preference).first()
    return settings is None or settings.get(preference, True)


def can_view_user_content(viewer, owner):
    if viewer.is_authenticated and viewer.pk == owner.pk:
        return True
    is_private = UserSettings.objects.filter(
        user_id=owner.pk,
    ).values_list("is_private", flat=True).first()
    if not is_private:
        return True
    if not viewer.is_authenticated:
        return False
    return Follow.objects.filter(follower=viewer, following=owner).exists()


def notification_preference_enabled(user, preference):
    return user_preference_enabled(user, preference)


class Follow(models.Model):
    follower = models.ForeignKey(User, on_delete=models.CASCADE, related_name='following_set')
    following = models.ForeignKey(User, on_delete=models.CASCADE, related_name='followers_set')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('follower', 'following')

    def __str__(self):
        return f"{self.follower.username} started following {self.following.username}!"
