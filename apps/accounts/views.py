import datetime
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, render, redirect
from django.http import JsonResponse
from django.urls import reverse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from apps.accounts.forms import (
    AccountPasswordChangeForm,
    LoginForm,
    ProfileForm,
    RegisterForm,
    UserSettingsForm,
)
from apps.accounts.models import (
    Follow,
    FollowRequest,
    User,
    UserSettings,
    can_view_user_content,
)
from apps.events.models import Event
from django.contrib.auth import login, logout


def _is_ajax(request):
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _form_errors(form):
    return form.errors.get_json_data()


def toggle_follow_relationship(follower, target):
    follow = Follow.objects.filter(follower=follower, following=target).first()
    if follow:
        follow.delete()
        return False, False

    is_private = UserSettings.objects.filter(
        user_id=target.pk,
    ).values_list("is_private", flat=True).first()
    if is_private:
        follow_request = FollowRequest.objects.filter(
            requester=follower,
            following=target,
        ).first()
        if follow_request:
            follow_request.delete()
            return False, False

        follow_request = FollowRequest.objects.create(
            requester=follower,
            following=target,
        )
        from apps.gamification.models import Notification

        display_name = follower.display_name or follower.username
        Notification.objects.create(
            recipient=target,
            follow_request=follow_request,
            category="community",
            title="Permintaan Mengikuti",
            message=f"{display_name} ingin mengikuti akun privatmu.",
        )
        return False, True

    FollowRequest.objects.filter(
        requester=follower,
        following=target,
    ).delete()
    Follow.objects.create(follower=follower, following=target)
    return True, False


def register(request):
    form = RegisterForm(request.POST or None, request.FILES or None)

    if request.method == "POST" and form.is_valid():
        form.save()
        if _is_ajax(request):
            return JsonResponse({
                "success": True,
                "redirect_url": reverse("apps.accounts:login"),
                "message": "Akun berhasil dibuat. Silakan login.",
            })
        messages.success(request, "Akun berhasil dibuat. Silakan login.")
        return redirect("apps.accounts:login")

    if request.method == "POST" and _is_ajax(request):
        return JsonResponse({"success": False, "errors": _form_errors(form)}, status=422)

    context = {
        "name": "Faaiz",
        "form": form,
    }
    return render(request, "register.html", context)

def login_user(request):
    form = LoginForm(request, data=request.POST or None)

    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        if _is_ajax(request):
            return JsonResponse({
                "success": True,
                "redirect_url": reverse("core:home"),
            })
        response = redirect("core:home")
        response.set_cookie('last_login', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        return response

    if request.method == "POST" and _is_ajax(request):
        return JsonResponse({"success": False, "errors": _form_errors(form)}, status=422)

    context = {
        "name": "Burhan",
        "form": form,
    }
    return render(request, "login.html", context)

def logout_user(request):
    logout(request)
    response = redirect("core:home")
    response.delete_cookie('last_login')
    return response


@login_required
def profile(request, user_id):
    profile_user = get_object_or_404(User, id=user_id)
    if not can_view_user_content(request.user, profile_user):
        context = {
            "profile_user": profile_user,
            "is_following": request.user.following.filter(pk=profile_user.pk).exists(),
            "follow_request_pending": FollowRequest.objects.filter(
                requester=request.user,
                following=profile_user,
            ).exists(),
            "follower_count": profile_user.followers_set.count(),
        }
        return render(request, "private_profile.html", context, status=404)
    active_tab = request.GET.get("tab", "activities")
    if active_tab not in {"activities", "events", "badges", "about"}:
        active_tab = "activities"

    activities = profile_user.activities.all()
    events = Event.objects.filter(
        Q(creator=profile_user) | Q(participants=profile_user)
    ).distinct()
    followers = profile_user.followers.all()
    following = profile_user.following.all()
    followed_user_ids = set(request.user.following.values_list("id", flat=True))
    context = {
        "profile_user": profile_user,
        "activities": activities,
        "profile_events": events,
        "followers": followers,
        "following_users": following,
        "followed_user_ids": followed_user_ids,
        "active_tab": active_tab,
        "activity_count": profile_user.activities.count(),
        "collected_total": profile_user.activities.aggregate(total=Sum("duration_minutes"))["total"] or 0,
        "follower_count": profile_user.followers_set.count(),
        "is_following": request.user.following.filter(pk=profile_user.pk).exists(),
        "follow_request_pending": FollowRequest.objects.filter(
            requester=request.user,
            following=profile_user,
        ).exists(),
    }
    return render(request, "profile.html", context)


@login_required
@require_POST
def follow_profile(request, user_id):
    profile_user = get_object_or_404(User, id=user_id)

    if request.user == profile_user:
        if _is_ajax(request):
            return JsonResponse({"error": "You cannot follow yourself."}, status=400)
        return redirect("apps.accounts:profile", user_id=profile_user.id)

    is_following, request_pending = toggle_follow_relationship(
        request.user,
        profile_user,
    )

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({
            "is_following": is_following,
            "request_pending": request_pending,
            "follower_count": profile_user.followers_set.count(),
        })

    return redirect("apps.accounts:profile", user_id=profile_user.id)


@login_required
@require_POST
def accept_follow_request(request, request_id):
    follow_request = get_object_or_404(
        FollowRequest.objects.select_related("requester", "following"),
        pk=request_id,
        following=request.user,
    )
    Follow.objects.get_or_create(
        follower=follow_request.requester,
        following=request.user,
    )
    follow_request.delete()
    return redirect("apps.gamification:notifications")


@login_required
@require_POST
def decline_follow_request(request, request_id):
    follow_request = get_object_or_404(
        FollowRequest,
        pk=request_id,
        following=request.user,
    )
    follow_request.delete()
    return redirect("apps.gamification:notifications")


@login_required
def edit_profile(request):
    user = request.user
    is_banner_only = (
        request.method == "POST"
        and ("banner" in request.FILES or "use_default_banner" in request.POST)
        and "display_name" not in request.POST
        and "bio" not in request.POST
    )
    if is_banner_only:
        use_default = request.POST.get("use_default_banner") in {"1", "true", "on"}
        if use_default:
            user.banner = None
            user.save(update_fields=["banner"])
        elif "banner" in request.FILES:
            upload = request.FILES["banner"]
            try:
                user._meta.get_field("banner").clean(upload, user)
            except Exception as exc:
                errors = {"banner": [{"message": str(exc)}]}
                if _is_ajax(request):
                    return JsonResponse({"success": False, "errors": errors}, status=422)
                messages.error(request, str(exc))
                return redirect("apps.accounts:profile", user_id=user.id)
            user.banner = upload
            user.save(update_fields=["banner"])
        if _is_ajax(request):
            return JsonResponse({
                "success": True,
                "message": "Banner berhasil diperbarui.",
                "profile": {
                    "display_name": user.display_name,
                    "bio": user.bio,
                    "profile_picture_url": (
                        user.profile_picture.url if user.profile_picture else ""
                    ),
                    "banner_url": user.banner.url if user.banner else "",
                },
            })
        messages.success(request, "Banner berhasil diperbarui.")
        return redirect("apps.accounts:profile", user_id=user.id)

    form = ProfileForm(
        request.POST or None,
        request.FILES or None,
        instance=request.user,
    )

    if request.method == "POST" and form.is_valid():
        updated_user = form.save()
        if _is_ajax(request):
            return JsonResponse({
                "success": True,
                "message": "Profil berhasil diperbarui.",
                "profile": {
                    "display_name": updated_user.display_name,
                    "bio": updated_user.bio,
                    "profile_picture_url": (
                        updated_user.profile_picture.url
                        if updated_user.profile_picture else ""
                    ),
                    "banner_url": (
                        updated_user.banner.url if updated_user.banner else ""
                    ),
                },
            })
        messages.success(request, "Profil berhasil diperbarui.")
        return redirect("apps.accounts:profile", user_id=request.user.id)

    if request.method == "POST" and _is_ajax(request):
        return JsonResponse({"success": False, "errors": _form_errors(form)}, status=422)
    
    context = {
        "form": form,
        "profile_user": user,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "display_name": user.display_name,
        "bio": user.bio,
        "profile_picture": user.profile_picture,
        "neighborhood": user.neighborhood,
        "website": user.website,
    }

    return render(request, "edit-profile.html", context)


@login_required
def settings(request):
    user_settings, _ = UserSettings.objects.get_or_create(user=request.user)
    if request.method == "POST":
        form = UserSettingsForm(request.POST, instance=user_settings)
        if form.is_valid():
            form.save()
            if _is_ajax(request):
                return JsonResponse({
                    "success": True,
                    "message": "Pengaturan berhasil disimpan.",
                    "redirect_url": reverse("core:home"),
                })
            messages.success(request, "Pengaturan berhasil disimpan.")
            return redirect("core:home")
        if _is_ajax(request):
            return JsonResponse({"success": False, "errors": _form_errors(form)}, status=422)
    else:
        form = UserSettingsForm(instance=user_settings)

    return render(
        request,
        "settings.html",
        {
            "form": form,
            "account_user": request.user,
        },
    )


@login_required
def change_password(request):
    if request.method == "POST":
        form = AccountPasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            form.save()
            if _is_ajax(request):
                return JsonResponse({
                    "success": True,
                    "message": "Password berhasil diubah.",
                    "redirect_url": reverse("apps.accounts:settings"),
                })
            messages.success(request, "Password berhasil diubah.")
            return redirect("apps.accounts:settings")
        if _is_ajax(request):
            return JsonResponse({"success": False, "errors": _form_errors(form)}, status=422)
    else:
        form = AccountPasswordChangeForm(request.user)

    return render(request, "password_change.html", {"form": form})
