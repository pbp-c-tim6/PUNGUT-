import datetime
from django.db.models import Sum
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from apps.accounts.forms import LoginForm, ProfileForm, RegisterForm
from django.contrib.auth import login, logout

def register(request):
    form = RegisterForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Akun berhasil dibuat. Silakan login.")
        return redirect("apps.accounts:login")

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
        response = redirect("core:home")
        response.set_cookie('last_login', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        return response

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
def profile(request):
    activities = request.user.activities.all()[:3]
    context = {
        "profile_user": request.user,
        "activities": activities,
        "activity_count": request.user.activities.count(),
        "collected_total": request.user.activities.aggregate(total=Sum("duration_minutes"))["total"] or 0,
        "follower_count": request.user.followers_set.count(),
    }
    return render(request, "profile.html", context)


@login_required
def edit_profile(request):
    user = request.user
    form = ProfileForm(request.POST or None, instance=request.user)

    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profil berhasil diperbarui.")
        return redirect("apps.accounts:profile")
    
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
