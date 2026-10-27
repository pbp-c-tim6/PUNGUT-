from django.contrib import admin

from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User  # Import your custom User model

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Edit form
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Profile', {
            'fields': ('display_name', 'bio', 'profile_picture', 'neighborhood', 'website'),
        }),
    )

    # Create form (used by "Add user" in admin)
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Profile', {
            'fields': ('display_name', 'bio', 'profile_picture', 'neighborhood', 'website'),
        }),
    )

# Register your models here.
