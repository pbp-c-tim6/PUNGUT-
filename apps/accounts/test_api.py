from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import Follow, FollowRequest, UserSettings

User = get_user_model()
URL = "/api/accounts/profile"


class AccountApiTests(APITestCase):
    def setUp(self):
        self.media_directory = TemporaryDirectory()
        self.addCleanup(self.media_directory.cleanup)
        media_override = override_settings(MEDIA_ROOT=self.media_directory.name)
        media_override.enable()
        self.addCleanup(media_override.disable)

        self.user = User.objects.create_user("member", password="password123")
        self.other = User.objects.create_user("other", password="password123")

    def test_post_profile_picture_upload_updates_authenticated_users_profile(self):
        self.client.force_authenticate(self.user)
        upload = SimpleUploadedFile(
            "avatar.png",
            b"\x89PNG\r\n\x1a\nvalid image",
            content_type="image/png",
        )

        response = self.client.post(
            f"{URL}/{self.user.pk}/",
            {"profile_picture": upload},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["profile_picture_url"].endswith(".png"))
        self.assertNotIn("profile_picture", response.json())
        self.user.refresh_from_db()
        self.assertTrue(self.user.profile_picture.name.startswith("profiles/"))

    def test_post_profile_update_requires_authentication_and_ownership(self):
        response = self.client.post(
            f"{URL}/{self.user.pk}/",
            {"display_name": "Updated"},
        )
        self.assertEqual(response.status_code, 401)

        self.client.force_authenticate(self.other)
        response = self.client.post(
            f"{URL}/{self.user.pk}/",
            {"display_name": "Updated"},
        )
        self.assertEqual(response.status_code, 403)

    def test_followers_and_following_endpoints_return_correct_users(self):
        follower = User.objects.create_user("follower", password="password123")
        followed = User.objects.create_user("followed", password="password123")
        Follow.objects.create(follower=follower, following=self.user)
        Follow.objects.create(follower=self.user, following=followed)

        followers_response = self.client.get(f"{URL}/{self.user.pk}/followers/")
        following_response = self.client.get(f"{URL}/{self.user.pk}/following/")

        self.assertEqual(followers_response.status_code, 200)
        self.assertEqual(
            [profile["username"] for profile in followers_response.json()],
            ["follower"],
        )
        self.assertEqual(following_response.status_code, 200)
        self.assertEqual(
            [profile["username"] for profile in following_response.json()],
            ["followed"],
        )

    def test_follow_lists_respect_private_profile_visibility(self):
        UserSettings.objects.create(user=self.user, is_private=True)

        response = self.client.get(f"{URL}/{self.user.pk}/followers/")

        self.assertEqual(response.status_code, 403)
        self.client.force_authenticate(self.user)
        response = self.client.get(f"{URL}/{self.user.pk}/following/")
        self.assertEqual(response.status_code, 200)

    def test_private_follow_api_creates_cancelable_pending_request(self):
        UserSettings.objects.create(user=self.other, is_private=True)
        self.client.force_authenticate(self.user)
        follow_url = f"{URL}/{self.other.pk}/follow/"

        response = self.client.post(follow_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["is_following"], False)
        self.assertEqual(response.json()["request_pending"], True)
        self.assertFalse(
            Follow.objects.filter(follower=self.user, following=self.other).exists()
        )
        self.assertTrue(
            FollowRequest.objects.filter(
                requester=self.user,
                following=self.other,
            ).exists()
        )

        response = self.client.post(follow_url)
        self.assertEqual(response.json()["request_pending"], False)
        self.assertFalse(FollowRequest.objects.exists())

    def test_authenticated_private_profile_preview_only_returns_allowed_fields(self):
        UserSettings.objects.create(user=self.other, is_private=True)
        self.other.display_name = "Private Member"
        self.other.save(update_fields=["display_name"])
        preview_url = f"{URL}/{self.other.pk}/preview/"

        response = self.client.get(preview_url)
        self.assertEqual(response.status_code, 401)

        self.client.force_authenticate(self.user)
        FollowRequest.objects.create(requester=self.user, following=self.other)
        response = self.client.get(preview_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "id": self.other.pk,
            "username": self.other.username,
            "display_name": "Private Member",
            "is_private": True,
            "is_following": False,
            "is_follow_request_pending": True,
        })

        FollowRequest.objects.filter(
            requester=self.user,
            following=self.other,
        ).delete()
        Follow.objects.create(follower=self.user, following=self.other)
        response = self.client.get(preview_url)
        self.assertEqual(response.json()["is_following"], True)
        self.assertEqual(response.json()["is_follow_request_pending"], False)
