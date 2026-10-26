from django.contrib.auth.models import AbstractUser
from django.db import models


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

    profile_picture = models.URLField(
        blank=True,
        null=True
    )

    neighborhood = models.CharField(
        max_length=150,
        blank=True
    )

    website = models.URLField(
        blank=True
    )

    def __str__(self):
        return self.username
