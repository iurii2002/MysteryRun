from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, StravaAccount

class CustomUserAdmin(UserAdmin):
    # Add the fields you want to display in the list view
    list_display = ['email', 'username', 'first_name', 'last_name', 'gender', 'date_of_birth', 'country', 'is_moderator']

    # Add filters for the list view
    list_filter = ['is_active', 'gender', 'is_moderator']

    # Add search fields
    search_fields = ['email', 'username', 'first_name', 'last_name']

    # Customize the fieldsets for the detail view
    fieldsets = [
        (None, {'fields': ['email', 'username', 'password']}),
        ('Personal info', {'fields': ['first_name', 'last_name', 'gender', 'date_of_birth', 'country']}),
        ('Permissions', {'fields': ['is_active', 'is_moderator', 'is_superuser', 'groups', 'user_permissions' ]}),
        ('Important dates', {'fields': ['last_login', 'date_joined']}),
    ]

    # Customize the fieldsets for adding a new user
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ['email', 'username', 'password1', 'password2', 'is_moderator'],
        }),
        ('Personal info', {
            'classes': ('wide',),
            'fields': ['first_name', 'last_name', 'gender', 'date_of_birth', 'country']}),
    )

    # Order users by email
    ordering = ['email']


# Register your model with the custom admin
admin.site.register(CustomUser, CustomUserAdmin)


admin.site.register(StravaAccount)