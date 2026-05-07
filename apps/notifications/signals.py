"""
Django Signals for Notification System

This module contains Django signals that automatically handle notification-related
events in the MysteryRun project. These signals are critical for ensuring users
are properly set up to receive notifications and are alerted immediately when
mystery runs begin.

The signal system provides:
1. Automatic notification settings creation for new users
2. Race start notification triggering when races become active
3. Robust error handling to prevent signal failures from breaking the main flow

Key Signals:
- create_notification_settings: Sets up default notification preferences for new users
- race_status_changed: Triggers notifications when mystery runs start

Note: Signals run synchronously by default. For production with high user volumes,
consider using async task queues for notification sending to avoid blocking
the main application flow.
"""

import logging
import datetime
from typing import Any, Type
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.core.exceptions import ValidationError

from .models import NotificationSettings, EmailPreference
from apps.runs.models import Event, EventResult

# Set up logging
logger = logging.getLogger(__name__)

# Get the user model
User = get_user_model()

# Store old trigger_time for further comparison
_event_old_trigger_times = {}


@receiver(post_save, sender=User)
def create_notification_settings(sender: Type[User], instance: User,
                                 created: bool, **kwargs: Any) -> None:
    """
    Automatically create default notification settings for new users.

    This signal handler ensures every new user has notification settings
    created immediately upon account creation. This is crucial for mystery
    runs because users need to be notifiable from the moment they sign up,
    as runs can start at any time.

    The signal creates settings with email notifications enabled by default,
    as email is the most reliable notification channel and doesn't require
    additional setup from the user.

    Args:
        sender (Type[User]): The User model class that sent the signal
        instance (User): The user instance that was saved
        created (bool): True if a new user was created (not just updated)
        **kwargs: Additional keyword arguments from the signal

    Note:
        This signal runs inside the same database transaction as user creation.
        If notification settings creation fails, the entire user creation
        will be rolled back, which is the desired behavior.

    Example:
        # This signal fires automatically when:
        user = User.objects.create_user(
            email='user@example.com',
            password='securepassword'
        )
        # user.notification_settings is now available
    """
    if not created:
        # Only process newly created users, not updates
        logger.debug(f"Skipping notification settings creation for existing user {instance.id}")
        return

    logger.info(f"Creating notification settings for new user {instance.id} ({instance.email})")

    try:
        # Check if settings somehow already exist (edge case protection)
        if hasattr(instance, 'notification_settings') and instance.notification_settings:
            logger.warning(
                f"User {instance.id} already has notification settings, skipping creation"
            )
            return

        default_email_pref, _ = EmailPreference.objects.get_or_create(
            name="Default (Everything allowed)",
            defaults={
                'event_notifications': True,
                'feature_announcements': True,
                'feedback_requests': True,
            }
        )

        # Create default notification settings
        notification_settings = NotificationSettings.objects.create(
            user=instance,
            email_enabled=True,  # Email is always enabled by default
            email_notification_preferences=default_email_pref,
            telegram_enabled=False,  # Requires additional setup
            whatsapp_enabled=False,  # Requires phone number
            sms_enabled=False,  # Requires phone number
        )

        logger.info(
            f"Successfully created notification settings {notification_settings.id} "
            f"for user {instance.id} with email notifications enabled"
        )

    except ValidationError as e:
        logger.error(
            f"Validation error creating notification settings for user {instance.id}: {e}"
        )
        # Re-raise to ensure transaction rollback
        raise

    except Exception as e:
        logger.error(
            f"Unexpected error creating notification settings for user {instance.id}: {e}",
            exc_info=True
        )
        # Re-raise to ensure transaction rollback
        raise


@receiver(pre_save, sender=Event)
def store_old_trigger_time(sender: Type, instance: Any, **kwargs: Any) -> None:
    """
    Save trigger time before event save, so that we can check it was none and just triggered
    """

    if hasattr(instance, 'pk') and instance.pk:
        try:
            old_instance = sender.objects.get(pk=instance.pk)
            _event_old_trigger_times[instance.pk] = old_instance.trigger_time
        except sender.DoesNotExist:
            _event_old_trigger_times[instance.pk] = None


@receiver(post_save, sender=Event)
def event_triggered(sender: Type, instance: Any, created: bool, **kwargs: Any) -> None:
    """
    Check if event is triggered on save
    When Event.trigger_time changes from None to something - send notification
    """

    if created:
        # Clear cash
        _event_old_trigger_times.pop(instance.pk, None)
        return

    if not hasattr(instance, 'trigger_time') or not hasattr(instance, 'id'):
        return

    # Get old trigger_time
    old_trigger_time = _event_old_trigger_times.get(instance.pk)
    
    # Clear cash
    _event_old_trigger_times.pop(instance.pk, None)
    
    # Check that trigger_time changed from None to datetime
    if old_trigger_time is None and instance.trigger_time is not None:
        if instance.trigger_time > timezone.now():
            logger.warning(f"Event {instance.id} has triggered after current time at {instance.trigger_time} - postpone notification notifications")
            return

        logger.info(f"Event {instance.id} was triggered at {instance.trigger_time} - starting notifications")

        try:
            from .tasks import send_race_start_notifications
            
            # Start sending notifications
            task_result = send_race_start_notifications.delay(instance.id)
            
            logger.info(
                f"Race notification task queued for event {instance.id}, "
                f"task_id: {task_result.id}"
            )
            
        except ImportError as e:
            logger.error(f"Cannot import notification task: {e}")

        except Exception as e:
            logger.error(f"Error queuing race notifications for event {instance.id}: {e}")


# ============================================================================
# Other signal
# ============================================================================

@receiver(post_save, sender=EventResult)
def result_status_changed(sender: Type, instance: Any, created: bool, **kwargs: Any) -> None:
    """
    Notification for result status change
    """

    # Check that has field
    if not hasattr(instance, 'verification_status'):
        return

    # Send verification status notification
    verification_status = instance.verification_status
    
    if verification_status in ['verified', 'rejected', 'pending']:
        logger.info(f"Result {instance.id} status changed to '{verification_status}'")
        
        try:
            from .tasks import send_result_notification
            
            task_result = send_result_notification.delay(instance.id, verification_status)
            
            logger.info(
                f"Result notification task queued for result {instance.id}, "
                f"status: {verification_status}, task_id: {task_result.id}"
            )
            
        except Exception as e:
            logger.error(f"Error queuing result notification: {e}")


# ============================================================================
# Support Functions
# ============================================================================

def validate_notification_settings(user: User) -> bool:
    """
    Validate that a user has properly configured notification settings.

    This function checks if a user has notification settings and if they
    have at least one valid notification channel configured. This is useful
    for ensuring users can receive critical race start notifications.

    Args:
        user (User): The user to validate

    Returns:
        bool: True if user has valid notification settings, False otherwise

    Example:
        if not validate_notification_settings(user):
            # Prompt user to configure notifications
            messages.warning(request, "Please configure your notification preferences")
    """
    if not user or not user.id:
        logger.warning("Cannot validate notification settings for invalid user")
        return False

    try:
        settings = user.notification_settings

        # Check if at least one notification channel is properly configured
        has_email = settings.email_enabled and user.email
        has_telegram = settings.telegram_enabled and settings.telegram_chat_id
        has_whatsapp = settings.whatsapp_enabled and settings.phone_number
        has_sms = settings.sms_enabled and settings.phone_number

        is_valid = has_email or has_telegram or has_whatsapp or has_sms

        logger.debug(
            f"Notification validation for user {user.id}: "
            f"email={has_email}, telegram={has_telegram}, "
            f"whatsapp={has_whatsapp}, sms={has_sms}, valid={is_valid}"
        )

        return is_valid

    except ObjectDoesNotExist:
        logger.warning(f"User {user.id} has no notification settings")
        return False
    except Exception as e:
        logger.error(f"Error validating notification settings for user {user.id}: {e}")
        return False


def get_users_without_notifications() -> list:
    """
    Get users list without notification
    """
    users_without_notifications = []
    
    for user in User.objects.filter(is_active=True):
        if not validate_notification_settings(user):
            users_without_notifications.append(user)
    
    return users_without_notifications