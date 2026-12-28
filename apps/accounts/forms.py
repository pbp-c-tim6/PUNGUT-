from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, UserCreationForm

from .models import User, UserSettings
from .regions import INDONESIA_CITIES


class RegisterForm(UserCreationForm):
    """
    A ModelForm (UserCreationForm subclasses ModelForm) for signing up.
    Handles password hashing and password validation (password1/password2).
    """

    class Meta:
        model = User
        fields = (
            "username",
            "email",
            "display_name",
            "bio",
            "profile_picture",
        )
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3}),
            "profile_picture": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png"}
            ),
        }

    bio = forms.CharField(
        required=False,
        max_length=160,
        strip=True,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make email required and unique-ish at the form level
        self.fields["email"].required = True

        # Add a CSS class to every field (handy for Bootstrap/Tailwind)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class LoginForm(AuthenticationForm):
    """
    Login form. Uses AuthenticationForm so credentials are actually
    verified via authenticate().
    """

    username = forms.CharField(
        widget=forms.TextInput(attrs={"autofocus": True, "placeholder": "Username"})
    )
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(attrs={"placeholder": "Password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class ProfileForm(forms.ModelForm):
    use_default_banner = forms.BooleanField(
        required=False,
        widget=forms.HiddenInput(),
    )
    bio = forms.CharField(
        required=False,
        max_length=160,
        strip=True,
        widget=forms.Textarea(
            attrs={
                "placeholder": "Ceritakan apa yang memotivasimu dalam kegiatan bersih-bersih...",
                "rows": 4,
                "maxlength": 160,
            }
        ),
    )

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "display_name",
            "bio",
            "neighborhood",
            "website",
            "profile_picture",
            "banner",
        )
        labels = {
            "first_name": "Nama Depan",
            "last_name": "Nama Belakang",
            "display_name": "Nama Tampilan",
            "bio": "Bio",
            "neighborhood": "Kota / Kabupaten",
            "website": "Website / Sosial Media",
            "profile_picture": "Foto Profil",
            "banner": "Banner Profil",
        }
        widgets = {
            "first_name": forms.TextInput(attrs={"placeholder": "Nama depan"}),
            "last_name": forms.TextInput(attrs={"placeholder": "Nama belakang"}),
            "display_name": forms.TextInput(attrs={"placeholder": "Nama Lengkap"}),
            "website": forms.URLInput(attrs={"placeholder": "https://"}),
            "profile_picture": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png"}
            ),
            "banner": forms.ClearableFileInput(
                attrs={"accept": "image/jpeg,image/png"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        city_choices = [("", "— Pilih Kota / Kabupaten —")]
        current_neighborhood = (self.initial.get("neighborhood") or "").strip()
        if current_neighborhood and current_neighborhood not in INDONESIA_CITIES:
            city_choices.append(
                (current_neighborhood, f"{current_neighborhood} (data lama)")
            )
        city_choices.extend((city, city) for city in INDONESIA_CITIES)
        self.fields["neighborhood"] = forms.ChoiceField(
            label="Kota / Kabupaten",
            required=False,
            choices=city_choices,
        )

        for field_name, field in self.fields.items():
            field.widget.attrs["class"] = "profile-input"

            current_value = self.initial.get(field_name)
            if current_value and field_name not in {
                "profile_picture",
                "banner",
                "neighborhood",
            }:
                field.widget.attrs["placeholder"] = str(current_value)

    def save(self, commit=True):
        user = super().save(commit=False)

        if self.cleaned_data.get("use_default_banner"):
            user.banner = None

        if commit:
            user.save()

        return user


class UserSettingsForm(forms.ModelForm):
    class Meta:
        model = UserSettings
        fields = (
            "notify_new_followers",
            "notify_comments",
            "notify_event_activity",
            "notify_activity_reviews",
            "notify_report_reviews",
            "notify_event_reminders",
            "is_private",
        )
        labels = {
            "notify_new_followers": "Pengikut baru",
            "notify_comments": "Komentar dan balasan",
            "notify_event_activity": "Aktivitas event dan ajakan",
            "notify_activity_reviews": "Hasil verifikasi aktivitas",
            "notify_report_reviews": "Hasil verifikasi laporan",
            "notify_event_reminders": "Pengingat event",
            "is_private": "Akun privat",
        }
        widgets = {
            "preferred_category": forms.Select(attrs={"class": "settings-select"}),
            "preferred_radius_km": forms.Select(attrs={"class": "settings-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in (
            "notify_new_followers",
            "notify_comments",
            "notify_event_activity",
            "notify_activity_reviews",
            "notify_report_reviews",
            "notify_event_reminders",
            "is_private",
        ):
            self.fields[field_name].widget.attrs["class"] = "settings-checkbox"


class AccountPasswordChangeForm(PasswordChangeForm):
    pass
