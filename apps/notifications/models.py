# apps/notifications/models.py

"""
Notification models for managing user notification preferences.

This module handles user settings for different notification channels
used to alert users when mystery runs begin.
"""

import logging
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError

logger = logging.getLogger(__name__)

class EmailPreference(models.Model):

    name = models.CharField(null=True, default='EmailPreference')

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='email_preferences',
        null=True,
        blank=True,
    )

    event_notifications = models.BooleanField(
        default=True,  # ✅ YES - Core product value
        help_text="Event registration, run start alerts, results, deadlines. Critical for event participation"
    )

    # do not need it as for now
    # newsletters = models.BooleanField(
    #     default=True,  # ✅ YES - Valuable content
    #     help_text="Monthly newsletter"
    # )

    feature_announcements = models.BooleanField(
        default=True,  # ✅ YES - Product updates they might care about
        help_text="New features and updates"
    )

    feedback_requests = models.BooleanField(
        default=True,  # ✅ YES - But rate-limited to 1/month
        help_text="Occasional feedback requests"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        """String representation shown in admin and dropdowns"""
        return f"{self.name}"

class NotificationSettings(models.Model):
    """
    User notification preferences for mystery run alerts.

    Stores user preferences for email, Telegram, WhatsApp, and SMS notifications.
    Since runs start randomly and users have 24 hours to complete them,
    having multiple notification channels increases delivery reliability.
    """

    id = models.AutoField(primary_key=True)

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notification_settings'
    )

    # Email notifications (always enabled)
    email_enabled = models.BooleanField(default=True)

    email_notification_preferences = models.ForeignKey(
        EmailPreference,
        on_delete=models.CASCADE,
        null=True,
    )

    # Telegram notifications
    telegram_enabled = models.BooleanField(default=False)
    telegram_chat_id = models.CharField(max_length=100, blank=True, null=True)

    # Phone-based notifications
    whatsapp_enabled = models.BooleanField(default=False)
    sms_enabled = models.BooleanField(default=False)
    phone_number = models.CharField(max_length=20, blank=True, null=True)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Notification Settings"
        verbose_name_plural = "Notification Settings"

    def __str__(self):
        return f"Notifications for {self.user.email}"

    def save(self, *args, **kwargs):
        """Save with basic logging."""
        is_new = self.pk is None
        action = "created" if is_new else "updated"

        logger.info(f"Notification settings {action} for user {self.user.id}")
        super().save(*args, **kwargs)

    def clean(self):
        """Basic validation for notification settings."""
        errors = {}

        # Check phone number if SMS/WhatsApp enabled
        if (self.sms_enabled or self.whatsapp_enabled) and not self.phone_number:
            errors['phone_number'] = "Phone number required for SMS/WhatsApp notifications"

        # Check telegram chat ID if Telegram enabled
        if self.telegram_enabled and not self.telegram_chat_id:
            errors['telegram_chat_id'] = "Telegram chat ID required for Telegram notifications"

        if errors:
            logger.warning(f"Validation errors for user {self.user.id}: {list(errors.keys())}")
            raise ValidationError(errors)

    def get_enabled_channels(self):
        """
        Get list of enabled notification channels.

        Returns:
            list: Names of enabled channels (e.g., ['email', 'telegram'])
        """
        channels = []

        if self.email_enabled:
            channels.append('email')
        if self.telegram_enabled and self.telegram_chat_id:
            channels.append('telegram')
        if self.sms_enabled and self.phone_number:
            channels.append('sms')
        if self.whatsapp_enabled and self.phone_number:
            channels.append('whatsapp')

        return channels

    @classmethod
    def get_users_for_notifications(cls):
        """
        Get all users with at least one notification channel enabled.

        Returns:
            QuerySet: Users who can receive notifications
        """
        return cls.objects.filter(
            models.Q(email_enabled=True) |
            models.Q(telegram_enabled=True, telegram_chat_id__isnull=False) |
            models.Q(sms_enabled=True, phone_number__isnull=False) |
            models.Q(whatsapp_enabled=True, phone_number__isnull=False)
        ).select_related('user')