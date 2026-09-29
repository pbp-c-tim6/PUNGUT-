from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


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
            "first_name",
            "last_name",
            "display_name",
            "bio",
            "profile_picture",
        )
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3}),
            "profile_picture": forms.URLInput(
                attrs={"placeholder": "https://example.com/me.jpg"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make email required and unique-ish at the form level
        self.fields["email"].required = True

        # Add a CSS class to every field (handy for Bootstrap/Tailwind)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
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