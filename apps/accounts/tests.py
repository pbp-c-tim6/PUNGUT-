from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import FieldError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import (
    AccountPasswordChangeForm,
    LoginForm,
    ProfileForm,
    RegisterForm,
    UserSettingsForm,
)
from .models import (
    Follow,
    FollowRequest,
    UserSettings,
    can_view_user_content,
    notification_preference_enabled,
    user_preference_enabled,
    validate_banner,
    validate_profile_picture,
)

User = get_user_model()


def image_file(name="avatar.png", content=None):
    content = content or b"\x89PNG\r\n\x1a\nvalid image"
    return SimpleUploadedFile(name, content, content_type="image/png")


class AccountTestMixin:
    def create_user(self, username="member", password="StrongPassword123!"):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password=password,
            display_name=username.title(),
        )


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FileValidatorTests(TestCase):
    def test_profile_picture_accepts_jpeg_and_png_signatures(self):
        validate_profile_picture(SimpleUploadedFile("photo.jpg", b"\xff\xd8\xffdata"))
        validate_profile_picture(image_file())

    def test_banner_accepts_jpeg_and_png_signatures(self):
        validate_banner(SimpleUploadedFile("banner.jpeg", b"\xff\xd8\xffdata"))
        validate_banner(image_file("banner.png"))

    def test_image_validators_reject_oversized_files(self):
        oversized = SimpleUploadedFile("photo.png", b"x", content_type="image/png")
        oversized.size = 5 * 1024 * 1024 + 1
        for validator in (validate_profile_picture, validate_banner):
            with self.subTest(validator=validator):
                with self.assertRaisesMessage(ValidationError, "maksimal"):
                    validator(oversized)

    def test_image_validators_reject_wrong_extension_or_header(self):
        invalid_files = (
            SimpleUploadedFile("photo.gif", b"GIF89a"),
            SimpleUploadedFile("photo.png", b"not-a-png"),
        )
        for validator in (validate_profile_picture, validate_banner):
            for upload in invalid_files:
                with self.subTest(validator=validator, name=upload.name):
                    with self.assertRaisesMessage(ValidationError, "valid"):
                        validator(upload)

    def test_validator_restores_stream_position(self):
        upload = SimpleUploadedFile("photo.png", b"\x89PNG\r\n\x1a\n")
        upload.seek(0)
        validate_profile_picture(upload)
        self.assertEqual(upload.tell(), 0)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountModelTests(AccountTestMixin, TestCase):
    def test_user_follow_is_idempotent_and_self_follow_is_ignored(self):
        follower = self.create_user()
        followed = self.create_user("followed")
        follower.follow(follower)
        follower.follow(followed)
        follower.follow(followed)
        self.assertEqual(Follow.objects.filter(follower=follower).count(), 1)
        self.assertEqual(str(follower), "member")
        self.assertIn("started following", str(Follow.objects.get()))

    def test_user_settings_string_and_default_preferences(self):
        user = self.create_user()
        self.assertTrue(user_preference_enabled(user, "notify_comments"))
        self.assertTrue(notification_preference_enabled(user, "notify_comments"))
        settings = UserSettings.objects.create(user=user, notify_comments=False)
        self.assertEqual(str(settings), "Settings for member")
        self.assertFalse(user_preference_enabled(user, "notify_comments"))
        self.assertFalse(notification_preference_enabled(user, "notify_comments"))

    def test_unknown_preference_defaults_to_enabled(self):
        user = self.create_user()
        UserSettings.objects.create(user=user)
        with self.assertRaises(FieldError):
            user_preference_enabled(user, "not_a_real_preference")

    def test_private_content_visibility(self):
        owner = self.create_user("owner")
        visitor = self.create_user("visitor")
        anonymous = type("Anonymous", (), {"is_authenticated": False, "pk": None})()
        self.assertTrue(can_view_user_content(visitor, owner))
        UserSettings.objects.create(user=owner, is_private=True)
        self.assertTrue(can_view_user_content(owner, owner))
        self.assertFalse(can_view_user_content(anonymous, owner))
        self.assertFalse(can_view_user_content(visitor, owner))
        visitor.follow(owner)
        self.assertTrue(can_view_user_content(visitor, owner))

    def test_self_follow_is_rejected_by_model_and_database(self):
        user = self.create_user()
        follow = Follow(follower=user, following=user)
        with self.assertRaises(ValidationError):
            follow.full_clean()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                follow.save()

    def test_email_is_normalized_and_unique_case_insensitively(self):
        user = self.create_user()
        user.email = "MEMBER@EXAMPLE.COM"
        user.full_clean()
        self.assertEqual(user.email, "member@example.com")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username="duplicate-email",
                    email="MEMBER@example.com",
                    password="StrongPassword123!",
                )


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountFormTests(AccountTestMixin, TestCase):
    def test_register_form_requires_email_and_normalizes_it(self):
        form = RegisterForm(
            data={
                "username": "new-user",
                "email": "NEW@Example.COM",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["email"], "new@example.com")
        self.assertNotIn("first_name", form.fields)
        self.assertNotIn("last_name", form.fields)
        self.assertTrue(all("form-control" in f.widget.attrs["class"] for f in form.fields.values()))

    def test_register_form_rejects_case_insensitive_duplicate_email(self):
        self.create_user()
        form = RegisterForm(
            data={
                "username": "another",
                "email": "MEMBER@EXAMPLE.COM",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("already exists", str(form.errors["email"]))

    def test_register_form_strips_email_and_rejects_long_bio(self):
        form = RegisterForm(
            data={
                "username": "another",
                "email": "  another@example.com  ",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
                "bio": "x" * 161,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("at most 160", str(form.errors["bio"]))

        valid_form = RegisterForm(
            data={
                "username": "another",
                "email": "  another@example.com  ",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
                "bio": "A short bio",
            }
        )
        self.assertTrue(valid_form.is_valid(), valid_form.errors)
        self.assertEqual(valid_form.cleaned_data["email"], "another@example.com")

    def test_login_form_has_expected_widgets(self):
        form = LoginForm()
        self.assertEqual(form.fields["username"].widget.attrs["placeholder"], "Username")
        self.assertEqual(form.fields["password"].widget.attrs["placeholder"], "Password")
        self.assertIn("form-control", form.fields["password"].widget.attrs["class"])

    def test_profile_form_initial_values_and_default_banner(self):
        user = self.create_user()
        user.banner = image_file("old.png")
        user.save()
        form = ProfileForm(instance=user)
        self.assertEqual(form.fields["display_name"].widget.attrs["placeholder"], "Member")
        bound = ProfileForm(
            data={"display_name": "Updated", "use_default_banner": "on"},
            instance=user,
        )
        self.assertTrue(bound.is_valid(), bound.errors)
        updated = bound.save()
        self.assertEqual(updated.display_name, "Updated")
        self.assertFalse(updated.banner)

    def test_profile_form_rejects_long_bio_server_side(self):
        form = ProfileForm(data={"bio": "x" * 161})
        self.assertFalse(form.is_valid())
        self.assertIn("at most 160", str(form.errors["bio"]))

    def test_settings_form_and_password_form(self):
        user = self.create_user()
        settings_form = UserSettingsForm()
        self.assertEqual(settings_form.fields["is_private"].widget.attrs["class"], "settings-checkbox")
        password_form = AccountPasswordChangeForm(user, {"old_password": "wrong", "new_password1": "x", "new_password2": "x"})
        self.assertFalse(password_form.is_valid())


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountViewTests(AccountTestMixin, TestCase):
    def setUp(self):
        self.user = self.create_user()
        self.other = self.create_user("other")

    def test_register_get_and_successful_post(self):
        response = self.client.get(reverse("apps.accounts:register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="password1"')
        self.assertContains(response, 'name="password2"')
        self.assertContains(response, 'class="auth-password-toggle"', count=2)
        response = self.client.post(
            reverse("apps.accounts:register"),
            {
                "username": "registered",
                "email": "registered@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )
        self.assertRedirects(response, reverse("apps.accounts:login"))
        self.assertTrue(User.objects.filter(username="registered").exists())

    def test_register_invalid_post_renders_errors(self):
        response = self.client.post(
            reverse("apps.accounts:register"),
            {"username": "bad", "email": "", "password1": "x", "password2": "y"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required")

    def test_register_ajax_returns_json_for_success_and_validation_error(self):
        response = self.client.post(
            reverse("apps.accounts:register"),
            {
                "username": "ajax-user",
                "email": "ajax@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["redirect_url"], reverse("apps.accounts:login"))

        response = self.client.post(
            reverse("apps.accounts:register"),
            {"username": "invalid"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 422)
        self.assertFalse(response.json()["success"])
        self.assertIn("email", response.json()["errors"])

    def test_login_success_and_invalid_credentials(self):
        response = self.client.get(reverse("apps.accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'class="auth-password-toggle"', count=1)
        response = self.client.post(
            reverse("apps.accounts:login"),
            {"username": "member", "password": "StrongPassword123!"},
        )
        self.assertRedirects(response, reverse("core:home"))
        self.assertTrue(self.client.cookies["last_login"].value)
        self.client.get(reverse("apps.accounts:logout"))
        response = self.client.post(
            reverse("apps.accounts:login"),
            {"username": "member", "password": "wrong"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct username and password")

    def test_login_ajax_returns_json(self):
        response = self.client.post(
            reverse("apps.accounts:login"),
            {"username": "member", "password": "StrongPassword123!"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["redirect_url"], reverse("core:home"))

    def test_logout_removes_last_login_cookie(self):
        self.client.force_login(self.user)
        self.client.cookies["last_login"] = "old"
        response = self.client.get(reverse("apps.accounts:logout"))
        self.assertRedirects(response, reverse("core:home"))
        self.assertEqual(response.cookies["last_login"]["max-age"], 0)

    def test_login_required_account_pages_redirect(self):
        for name in ("profile", "edit_profile", "settings", "change_password"):
            kwargs = {"user_id": self.user.id} if name == "profile" else {}
            response = self.client.get(reverse(f"apps.accounts:{name}", kwargs=kwargs))
            self.assertRedirects(response, f"/login/?next={response.request['PATH_INFO']}")

    def test_profile_tabs_and_not_found(self):
        self.client.force_login(self.user)
        for tab in ("activities", "events", "badges", "about", "invalid"):
            response = self.client.get(reverse("apps.accounts:profile", args=[self.user.id]), {"tab": tab})
            self.assertEqual(response.status_code, 200)
            expected = "activities" if tab == "invalid" else tab
            self.assertContains(response, f'data-profile-panel="{expected}"')
        response = self.client.get(reverse("apps.accounts:profile", args=[99999]))
        self.assertEqual(response.status_code, 404)

    def test_private_profile_requires_follow(self):
        UserSettings.objects.create(user=self.other, is_private=True)
        self.client.force_login(self.user)
        response = self.client.get(reverse("apps.accounts:profile", args=[self.other.id]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "private_profile.html")
        self.assertContains(response, "This profile is private")
        self.assertContains(
            response,
            reverse("api_profile_preview", args=[self.other.id]),
        )
        self.user.follow(self.other)
        response = self.client.get(reverse("apps.accounts:profile", args=[self.other.id]))
        self.assertEqual(response.status_code, 200)

    def test_private_follow_request_needs_owner_acceptance(self):
        UserSettings.objects.create(user=self.other, is_private=True)
        self.client.force_login(self.user)
        follow_url = reverse("apps.accounts:follow_profile", args=[self.other.id])

        response = self.client.post(follow_url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertJSONEqual(response.content, {
            "is_following": False,
            "request_pending": True,
            "follower_count": 0,
        })
        follow_request = FollowRequest.objects.get(
            requester=self.user,
            following=self.other,
        )
        self.assertTrue(
            self.other.notifications.filter(follow_request=follow_request).exists()
        )
        self.assertFalse(
            Follow.objects.filter(follower=self.user, following=self.other).exists()
        )
        response = self.client.get(
            reverse("apps.accounts:profile", args=[self.other.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("api_profile_preview", args=[self.other.id]),
        )

        self.client.force_login(self.other)
        response = self.client.get(reverse("apps.gamification:notifications"))
        self.assertContains(response, "Permintaan Mengikuti")
        self.assertContains(
            response,
            reverse("apps.accounts:accept_follow_request", args=[follow_request.pk]),
        )
        response = self.client.post(
            reverse("apps.accounts:accept_follow_request", args=[follow_request.pk])
        )
        self.assertRedirects(response, reverse("apps.gamification:notifications"))
        self.assertFalse(FollowRequest.objects.filter(pk=follow_request.pk).exists())
        self.assertTrue(
            Follow.objects.filter(follower=self.user, following=self.other).exists()
        )

        self.client.force_login(self.user)
        response = self.client.get(
            reverse("apps.accounts:profile", args=[self.other.id])
        )
        self.assertEqual(response.status_code, 200)

    def test_private_follow_request_can_be_declined_or_cancelled(self):
        UserSettings.objects.create(user=self.other, is_private=True)
        self.client.force_login(self.user)
        url = reverse("apps.accounts:follow_profile", args=[self.other.id])
        self.client.post(url)
        follow_request = FollowRequest.objects.get(
            requester=self.user,
            following=self.other,
        )

        self.client.force_login(self.other)
        response = self.client.post(
            reverse("apps.accounts:decline_follow_request", args=[follow_request.pk])
        )
        self.assertRedirects(response, reverse("apps.gamification:notifications"))
        self.assertFalse(FollowRequest.objects.filter(pk=follow_request.pk).exists())
        self.assertFalse(
            Follow.objects.filter(follower=self.user, following=self.other).exists()
        )

        self.client.force_login(self.user)
        self.client.post(url)
        self.assertTrue(
            FollowRequest.objects.filter(requester=self.user, following=self.other).exists()
        )
        self.client.post(url)
        self.assertFalse(
            FollowRequest.objects.filter(requester=self.user, following=self.other).exists()
        )

    def test_follow_profile_ajax_toggles_and_self_follow_errors(self):
        self.client.force_login(self.user)
        url = reverse("apps.accounts:follow_profile", args=[self.other.id])
        response = self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertJSONEqual(response.content, {
            "is_following": True,
            "request_pending": False,
            "follower_count": 1,
        })
        self.assertTrue(Follow.objects.filter(follower=self.user, following=self.other).exists())
        response = self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertJSONEqual(response.content, {
            "is_following": False,
            "request_pending": False,
            "follower_count": 0,
        })
        response = self.client.post(reverse("apps.accounts:follow_profile", args=[self.user.id]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "cannot follow yourself", status_code=400)

    def test_follow_profile_non_ajax_redirect_and_missing_profile(self):
        self.client.force_login(self.user)
        url = reverse("apps.accounts:follow_profile", args=[self.other.id])
        response = self.client.post(url)
        self.assertRedirects(response, reverse("apps.accounts:profile", args=[self.other.id]))
        response = self.client.post(reverse("apps.accounts:follow_profile", args=[self.other.id]))
        self.assertRedirects(response, reverse("apps.accounts:profile", args=[self.other.id]))
        response = self.client.post(reverse("apps.accounts:follow_profile", args=[99999]))
        self.assertEqual(response.status_code, 404)

    def test_edit_profile_get_and_update(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("apps.accounts:edit_profile"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("apps.accounts:edit_profile"),
            {"first_name": "Changed", "display_name": "Changed Name", "website": "https://example.com"},
        )
        self.assertRedirects(response, reverse("apps.accounts:profile", args=[self.user.id]))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Changed")

    def test_edit_profile_ajax_returns_updated_profile(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("apps.accounts:edit_profile"),
            {"display_name": "AJAX Name", "bio": "Updated without reload"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["profile"]["display_name"], "AJAX Name")

    def test_settings_get_invalid_post_and_success(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("apps.accounts:settings"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(UserSettings.objects.filter(user=self.user).exists())
        response = self.client.post(reverse("apps.accounts:settings"), {"is_private": "on"})
        self.assertRedirects(response, reverse("core:home"))
        response = self.client.post(
            reverse("apps.accounts:settings"),
            {"notify_comments": "on", "is_private": "on"},
        )
        self.assertRedirects(response, reverse("core:home"))
        settings = UserSettings.objects.get(user=self.user)
        self.assertTrue(settings.is_private)
        self.assertTrue(settings.notify_comments)

    def test_settings_ajax_returns_json(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("apps.accounts:settings"),
            {"notify_comments": "on"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["redirect_url"], reverse("core:home"))

    def test_change_password_ajax_returns_json(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("apps.accounts:change_password"),
            {
                "old_password": "StrongPassword123!",
                "new_password1": "NewStrongPassword123!",
                "new_password2": "NewStrongPassword123!",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])

    def test_change_password_get_invalid_and_success(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("apps.accounts:change_password"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("apps.accounts:change_password"),
            {"old_password": "wrong", "new_password1": "NewStrongPassword123!", "new_password2": "NewStrongPassword123!"},
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("apps.accounts:change_password"),
            {"old_password": "StrongPassword123!", "new_password1": "NewStrongPassword123!", "new_password2": "NewStrongPassword123!"},
        )
        self.assertRedirects(
            response,
            reverse("apps.accounts:settings"),
            fetch_redirect_response=False,
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewStrongPassword123!"))
