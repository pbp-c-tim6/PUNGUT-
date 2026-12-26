from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from pathlib import Path


MAX_UPLOAD_SIZE = 5 * 1024 * 1024


def _validate_image_upload(upload, label):
    if upload.size > MAX_UPLOAD_SIZE:
        raise ValidationError(f"{label} maksimal berukuran 5 MB.")

    extension = Path(upload.name).suffix.lower()
    valid_headers = {
        ".jpg": b"\xff\xd8\xff",
        ".jpeg": b"\xff\xd8\xff",
        ".png": b"\x89PNG\r\n\x1a\n",
    }
    if extension not in valid_headers:
        raise ValidationError(f"Pilih {label.lower()} JPG atau PNG yang valid.")

    position = upload.tell() if hasattr(upload, "tell") else None
    header = upload.read(8)
    if hasattr(upload, "seek"):
        upload.seek(position or 0)

    if not header.startswith(valid_headers[extension]):
        raise ValidationError(f"Pilih {label.lower()} JPG atau PNG yang valid.")


def validate_profile_picture(upload):
    _validate_image_upload(upload, "Foto profil")


def validate_banner(upload):
    _validate_image_upload(upload, "Banner")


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
        blank=True,
        validators=[MaxLengthValidator(160)],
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

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="accounts_user_email_ci_unique",
            ),
        ]

    def clean(self):
        super().clean()
        self.email = self.email.strip().lower()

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
        constraints = [
            models.CheckConstraint(
                condition=~Q(follower=F("following")),
                name="accounts_follow_no_self_follow",
            ),
        ]

    def clean(self):
        super().clean()
        if self.follower_id and self.follower_id == self.following_id:
            raise ValidationError("Users cannot follow themselves.")

    def __str__(self):
        return f"{self.follower.username} started following {self.following.username}!"


class FollowRequest(models.Model):
    requester = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="sent_follow_requests",
    )
    following = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="received_follow_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("requester", "following"),
                name="accounts_unique_follow_request",
            ),
            models.CheckConstraint(
                condition=~Q(requester=F("following")),
                name="accounts_follow_request_no_self",
            ),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.requester.username} requested to follow {self.following.username}"
