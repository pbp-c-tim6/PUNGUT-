from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from apps.accounts.models import UserSettings

from .models import ActivityLog, Comment, Like

URL = "/api/activity"


class ActivityApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.kevin = User.objects.create_user("kevin", password="password123", display_name="Kevin Ryan")
        self.budi = User.objects.create_user("budi", password="password123")
        self.superuser = User.objects.create_superuser("adminuser", password="password123")

        self.act1 = ActivityLog.objects.create(
            user=self.kevin,
            title="Aksi Bersih Pantai",
            location="Pantai Ancol",
            duration_minutes=60,
            waste_collected=5.5,
            verification_status="not_required",
        )
        self.act2 = ActivityLog.objects.create(
            user=self.budi,
            title="Clean-up Taman",
            location="Taman Kota",
            duration_minutes=30,
            waste_collected=2.0,
            verification_status="not_required",
        )

        self.token = Token.objects.create(user=self.kevin)
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Token {self.token.key}"}

    def test_guest_can_list_feed(self):
        res = self.client.get(f"{URL}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(len(data), 2)
        titles = [item["title"] for item in data]
        self.assertIn("Aksi Bersih Pantai", titles)
        self.assertIn("Clean-up Taman", titles)

    def test_filter_min_waste_and_query(self):
        res_waste = self.client.get(f"{URL}/?min_waste=5.0")
        self.assertEqual(res_waste.status_code, status.HTTP_200_OK)
        data = res_waste.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["title"], "Aksi Bersih Pantai")

        res_q = self.client.get(f"{URL}/?q=taman")
        self.assertEqual(res_q.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_q.json()), 1)
        self.assertEqual(res_q.json()[0]["location"], "Taman Kota")

    def test_get_detail_activity(self):
        res = self.client.get(f"{URL}/{self.act1.pk}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(data["title"], "Aksi Bersih Pantai")
        self.assertEqual(data["author_name"], "Kevin Ryan")
        self.assertEqual(data["waste_collected"], 5.5)

    def test_list_activities_for_user(self):
        response = self.client.get(f"{URL}/users/{self.kevin.pk}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [activity["id"] for activity in response.json()],
            [self.act1.pk],
        )

    def test_user_activity_list_respects_private_profiles(self):
        UserSettings.objects.create(user=self.kevin, is_private=True)

        response = self.client.get(f"{URL}/users/{self.kevin.pk}/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.kevin)
        response = self.client.get(f"{URL}/users/{self.kevin.pk}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_activity_detail_respects_private_profiles(self):
        UserSettings.objects.create(user=self.kevin, is_private=True)

        self.client.force_authenticate(self.budi)
        response = self.client.get(f"{URL}/{self.act1.pk}/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.kevin)
        response = self.client.get(f"{URL}/{self.act1.pk}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_activity_requires_auth(self):
        payload = {
            "title": "Aktivitas Baru",
            "duration_minutes": 45,
            "waste_collected": 3.0,
        }
        res_guest = self.client.post(f"{URL}/create/", payload)
        self.assertEqual(res_guest.status_code, status.HTTP_401_UNAUTHORIZED)

        res_auth = self.client.post(f"{URL}/create/", payload, **self.auth_headers)
        self.assertEqual(res_auth.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_auth.json()["title"], "Aktivitas Baru")
        self.assertEqual(res_auth.json()["author_username"], "kevin")

    def test_toggle_like_activity(self):
        # Like
        res_like = self.client.post(f"{URL}/{self.act1.pk}/like/", **self.auth_headers)
        self.assertEqual(res_like.status_code, status.HTTP_200_OK)
        self.assertTrue(res_like.json()["liked"])
        self.assertEqual(res_like.json()["total_likes"], 1)

        # Unlike
        res_unlike = self.client.post(f"{URL}/{self.act1.pk}/like/", **self.auth_headers)
        self.assertEqual(res_unlike.status_code, status.HTTP_200_OK)
        self.assertFalse(res_unlike.json()["liked"])
        self.assertEqual(res_unlike.json()["total_likes"], 0)

    def test_comments_get_and_post(self):
        # Get empty comments
        res_get = self.client.get(f"{URL}/{self.act1.pk}/comments/")
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        self.assertEqual(res_get.json(), [])

        # Post comment
        res_post = self.client.post(
            f"{URL}/{self.act1.pk}/comments/",
            {"content": "Keren aksinya!"},
            **self.auth_headers,
        )
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_post.json()["content"], "Keren aksinya!")
        self.assertEqual(res_post.json()["author_username"], "kevin")
        self.assertEqual(res_post.json()["user_id"], self.kevin.pk)

    def test_delete_activity_permissions(self):
        # Other user cannot delete
        budi_token = Token.objects.create(user=self.budi)
        budi_headers = {"HTTP_AUTHORIZATION": f"Token {budi_token.key}"}
        res_forbidden = self.client.delete(f"{URL}/{self.act1.pk}/", **budi_headers)
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Author can delete standalone activity
        res_ok = self.client.delete(f"{URL}/{self.act1.pk}/", **self.auth_headers)
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.assertFalse(ActivityLog.objects.filter(pk=self.act1.pk).exists())
