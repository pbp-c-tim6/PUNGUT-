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

class Follow(models.Model):
    follower = models.ForeignKey(User, on_delete=models.CASCADE, related_name='following_set')
    following = models.ForeignKey(User, on_delete=models.CASCADE, related_name='followers_set')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('follower', 'following')

    def __str__(self):
        return f"{self.follower.username} started following {self.following.username}!"
