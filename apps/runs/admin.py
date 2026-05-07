"""
Django admin configuration for MysteryRun application.

This module configures the Django admin interface for managing mystery running events,
user registrations, activities, and results. It provides customized admin views for
efficient management of the application's core functionality.
"""

from django.contrib import admin
from .models import Event, Distance, EventRegistration, UserActivity, EventResult, StravaAccount, StravaActivity

# Simple admin registration for models that don't need customization
admin.site.register(UserActivity)
admin.site.register(StravaActivity)


class EventResultAdmin(admin.ModelAdmin):
    """Admin interface for EventResult model.

    Provides a customized admin view for managing event results with enhanced
    list display showing key information for result verification and management.

    Attributes:
        list_display (list): Fields displayed in the admin list view including
            user, event name, verification status, and formatted completion time.
    """
    list_display = ["registration__user__username", "registration__event__name", "verification_status",
                    "gross_time_formatted"]


admin.site.register(EventResult, EventResultAdmin)


class EventRegistrationAdmin(admin.ModelAdmin):
    """Admin interface for EventRegistration model.

    Provides a customized admin view for managing event registrations with
    essential information for tracking participant status and event participation.

    Attributes:
        list_display (list): Fields displayed in the admin list view including
            user, chosen distance, registration status, and event name.
    """
    list_display = ["user", "distance", "status", "event__name"]


admin.site.register(EventRegistration, EventRegistrationAdmin)


class DistanceAdmin(admin.ModelAdmin):
    """Admin interface for Distance model.

    Provides a simple admin view for managing available race distances
    with clear display of distance names and their kilometer values.

    Attributes:
        list_display (list): Fields displayed in the admin list view showing
            the human-readable name and actual distance in kilometers.
    """
    list_display = ["name", "distance_km"]


admin.site.register(Distance, DistanceAdmin)


class EventAdmin(admin.ModelAdmin):
    """Admin interface for Event model.

    Provides a comprehensive admin view for managing mystery running events
    with key timing and status information for event administration.

    Attributes:
        list_display (list): Fields displayed in the admin list view including
            event name, registration status, time windows, and trigger time.
            This allows administrators to quickly see event status and timing.
    """
    list_display = ["name", "is_registration_open", "start_window", "end_window", "trigger_time"]


admin.site.register(Event, EventAdmin)