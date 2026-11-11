from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase


class SharedApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="budi", password="rahasia123")

    def test_api_root_is_public(self):
        res = self.client.get("/api/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("gamification", res.json()["modules"])

    def test_login_returns_token_and_user(self):
        res = self.client.post("/api/auth/token/", {"username": "budi", "password": "rahasia123"})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["token"], Token.objects.get(user=self.user).key)
        self.assertEqual(body["user"]["username"], "budi")
        self.assertFalse(body["user"]["is_admin"])

    def test_login_wrong_password(self):
        res = self.client.post("/api/auth/token/", {"username": "budi", "password": "salah"})
        self.assertEqual(res.status_code, 400)

    def test_banned_user_cannot_login(self):
        self.user.is_active = False
        self.user.save()
        res = self.client.post("/api/auth/token/", {"username": "budi", "password": "rahasia123"})
        self.assertEqual(res.status_code, 400)

    def test_me_requires_token(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        token = Token.objects.create(user=self.user)
        res = self.client.get("/api/auth/me/", HTTP_AUTHORIZATION=f"Token {token.key}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["username"], "budi")

    def test_logout_deletes_token(self):
        token = Token.objects.create(user=self.user)
        res = self.client.post("/api/auth/logout/", HTTP_AUTHORIZATION=f"Token {token.key}")
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
