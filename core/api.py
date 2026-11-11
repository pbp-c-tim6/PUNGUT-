"""Endpoint API bersama (dipakai semua modul di aplikasi Flutter).

- GET  /api/              -> cek server hidup + daftar prefix modul
- POST /api/auth/token/   -> login, body {username, password}, balikan {token, user}
- POST /api/auth/logout/  -> hapus token user yang sedang login
- GET  /api/auth/me/      -> data singkat user yang sedang login
"""

from rest_framework import serializers, status
from rest_framework.authtoken.models import Token
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response


class CurrentUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    display_name = serializers.SerializerMethodField()
    is_admin = serializers.SerializerMethodField()

    def get_display_name(self, user):
        return getattr(user, "display_name", "") or user.username

    def get_is_admin(self, user):
        return user.is_staff or user.is_superuser


@api_view(["GET"])
@permission_classes([AllowAny])
def api_root(request):
    return Response({
        "name": "PUNGUT API",
        "modules": {
            "auth": "/api/auth/",
            "accounts": "/api/accounts/",
            "events": "/api/events/",
            "maps": "/api/maps/",
            "activity": "/api/activity/",
            "gamification": "/api/gamification/",
        },
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def login_token(request):
    # authenticate() menolak user yang di-ban (is_active=False).
    serializer = AuthTokenSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    user = serializer.validated_data["user"]
    token, _ = Token.objects.get_or_create(user=user)
    return Response({"token": token.key, "user": CurrentUserSerializer(user).data})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout_token(request):
    Token.objects.filter(user=request.user).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    return Response(CurrentUserSerializer(request.user).data)
