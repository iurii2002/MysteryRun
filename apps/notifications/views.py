# apps/notifications/views.py

"""
Оновлені views для налаштування сповіщень
Використовують новий NotificationService і Celery таски
"""

import logging
import secrets
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.contrib import messages
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST, require_http_methods
from django.core.mail import send_mail
from django.conf import settings
from django.core.cache import cache

from .models import NotificationSettings, EmailPreference
from .forms import NotificationSettingsForm

logger = logging.getLogger(__name__)

@login_required
def unsubscribe_nonessential_view(request):
    """Unsubscribe from non-essential emails, keep event notifications"""
    if request.method == 'POST':
        try:
            email_preferences, _ = EmailPreference.objects.get_or_create(
                user=request.user,
                defaults={'name': f"{request.user.email} preferences"}
            )

            # Keep event notifications, disable others
            email_preferences.event_notifications = True  # Keep this!
            email_preferences.feature_announcements = False
            email_preferences.feedback_requests = False
            email_preferences.save()

            user_notification, _ = NotificationSettings.objects.get_or_create(
                user=request.user
            )
            user_notification.email_notification_preferences = email_preferences
            user_notification.save()

            logger.info(f"User {request.user.id} unsubscribed from non-essential emails")
            messages.success(
                request,
                'You have been unsubscribed from non-essential emails. '
                'You will still receive important race notifications.'
            )

        except Exception as e:
            logger.error(f"Unsubscribe non-essential error for user {request.user.id}: {e}")
            messages.error(request, 'Failed to update preferences. Please try again.')

    return redirect('notifications:email_preferences')


@login_required
def email_preferences_view(request):
    logger.debug(f"User {request.user.id} accessing email notification preferences")

    # Get or create notification settings for the user
    notification_settings, created = NotificationSettings.objects.get_or_create(
        user=request.user,
        defaults={
            'name': f"{request.user.email} preferences",
            'email_enabled': True
        }
    )

    if created:
        return redirect('notifications:notifications')

    if request.method == 'GET':
        # Show current email preferences page
        email_preferences = notification_settings.email_notification_preferences
        logger.debug(f"User {request.user.id} viewing current email preferences - {email_preferences}")
        context = {
            'user': request.user,
            'current_email_preferences': email_preferences
        }
        return render(request, 'users/email_preferences.html', context)

    if request.method == 'POST':
        # update notification settings
        try:
            logger.info(f"User {request.user.id} updating email preferences")

            current_preferences, _ = EmailPreference.objects.get_or_create(
                user=request.user
            )
            current_preferences.name = str(request.user.email) + ' preferences'
            current_preferences.event_notifications = request.POST.get('event_notifications', '') == 'on'
            current_preferences.feature_announcements = request.POST.get('feature_announcements', '') == 'on'
            current_preferences.feedback_requests = request.POST.get('feedback_requests', '') == 'on'
            current_preferences.save()

            logger.info(f"User {request.user.id} new preferences - "
                        f"Critical: {current_preferences.event_notifications}, "
                        f"Feature Announcements: {current_preferences.feature_announcements}, "
                        f"Feedback Requests: {current_preferences.feedback_requests}"
                        )

            user_notification, _ = NotificationSettings.objects.get_or_create(
                user=request.user
            )
            user_notification.email_notification_preferences = current_preferences
            user_notification.save()

            messages.success(request, 'User notification preferences successfully updated.')

            return redirect('notifications:email_preferences')

        except Exception as e:
            logger.error(f"User notification preferences update error for user {request.user.id}: {e}")
            messages.error(request, 'Failed to update notification preferences. Please contact team.')

        return redirect('notifications:notifications')


@login_required
def notification_settings_view(request):
    """
    Main notification settings page where users configure their preferences.

    Users can enable/disable different notification channels (email, Telegram, SMS, WhatsApp)
    to receive alerts when mystery runs begin.
    """
    logger.debug(f"User {request.user.id} accessing notification settings")

    # Get or create notification settings for the user
    notification_settings, created = NotificationSettings.objects.get_or_create(
        user=request.user,
        defaults={'email_enabled': True}
    )

    if created:
        logger.info(f"Created new notification settings for user {request.user.id}")

    if request.method == 'POST':
        form = NotificationSettingsForm(request.POST, instance=notification_settings)

        if form.is_valid():
            form.save()
            logger.info(f"User {request.user.id} updated notification settings")
            messages.success(request, 'Notification settings saved successfully.')
            return redirect(request.path)
        else:
            logger.warning(f"Invalid notification settings form for user {request.user.id}")
            for error in form.non_field_errors():
                messages.error(request, error)
    else:
        form = NotificationSettingsForm(instance=notification_settings)

    # Check if Telegram is connected
    telegram_connected = bool(notification_settings.telegram_chat_id)

    context = {
        'form': form,
        'notification_settings': notification_settings,
        'telegram_connected': telegram_connected,
        'telegram_bot_username': getattr(settings, 'TELEGRAM_BOT_USERNAME', 'MysteryRunBot'),
        'user': request.user,
    }

    return render(request, 'users/notification.html', context)


@login_required
@csrf_protect
def connect_telegram(request):
    """
    Connect user's Telegram account for instant race notifications.
    """

    logger.debug(f"User {request.user.id} attempting Telegram connection")

    # Generate unique token for user
    token = secrets.token_urlsafe(32)

    cache.set(f"tg_connect_{token}", request.user.id, timeout=300)  # 5 minutes

    # Create deep link
    bot_username = settings.TELEGRAM_BOT_USERNAME
    deep_link = f"https://t.me/{bot_username}?start={token}"

    return render(request, 'users/connect_telegram.html', {'deep_link': deep_link})


@login_required
@csrf_protect
def disconnect_telegram(request):
    """
    Disconnect user's Telegram account.

    Shows confirmation page on GET, removes connection on POST.
    """
    # Check if user has Telegram connected
    notification_settings = NotificationSettings.objects.filter(
        user=request.user,
        telegram_enabled=True,
        telegram_chat_id__isnull=False
    ).exclude(telegram_chat_id='').first()

    if not notification_settings:
        logger.debug(f"User {request.user.id} attempted to disconnect non-existent Telegram")
        messages.warning(request, 'Telegram is not connected.')
        return redirect('notifications:notifications')

    if request.method == 'GET':
        # Show confirmation page
        logger.debug(f"User {request.user.id} viewing Telegram disconnect confirmation")
        context = {
            'telegram_chat_id': notification_settings.telegram_chat_id,
            'connection_date': notification_settings.updated_at,
        }
        return render(request, 'users/disconnect_telegram_confirm.html', context)

    elif request.method == 'POST':
        # Disconnect Telegram
        try:
            logger.info(f"User {request.user.id} disconnecting Telegram")
            notification_settings.telegram_enabled = False
            notification_settings.telegram_chat_id = None
            notification_settings.save()

            messages.success(request, 'Telegram has been disconnected successfully.')
        except Exception as e:
            logger.error(f"Telegram disconnect error for user {request.user.id}: {e}")
            messages.error(request, 'Failed to disconnect Telegram. Please try again.')

        return redirect('notifications:notifications')


@login_required
@csrf_protect
def test_tg_notification(request):
    """
    Send test notification to verify Telegram connection works.

    Shows confirmation page on GET, sends test message on POST.
    """
    # Check if user has Telegram connected
    notification_settings = NotificationSettings.objects.filter(
        user=request.user,
        telegram_enabled=True,
        telegram_chat_id__isnull=False
    ).exclude(telegram_chat_id='').first()

    if not notification_settings:
        logger.warning(f"User {request.user.id} attempted test notification without Telegram connected")
        messages.error(request, 'Telegram is not connected. Please connect first.')
        return redirect('notifications:notifications')

    if request.method == 'GET':
        # Show confirmation page
        logger.debug(f"User {request.user.id} viewing test notification confirmation")
        context = {
            'telegram_bot_username': settings.TELEGRAM_BOT_USERNAME,
        }
        return render(request, 'users/test_notification_confirm.html', context)

    elif request.method == 'POST':
        # Send test notification
        try:
            logger.info(f"Queuing test notification for user {request.user.id}")

            from .tasks import send_tg_test_notification
            task_result = send_tg_test_notification.delay(request.user.id)

            logger.info(f"Test notification task queued for user {request.user.id}, task_id: {task_result.id}")
            messages.success(request, 'Test message has been sent! Check your Telegram.')

        except Exception as e:
            logger.error(f"Test notification failed for user {request.user.id}: {e}")
            messages.error(request, 'Failed to send test notification. Please try again.')

        return redirect('notifications:notifications')

@require_http_methods(["GET", "POST"])
def contact_view(request):
    """
    Handle contact form submissions.

    Sends emails to support team and confirmation to user.
    """
    if request.method == 'POST':
        logger.debug("Processing contact form submission")

        name = request.POST.get('name', '')
        email = request.POST.get('email', '')
        subject_category = request.POST.get('subject_category', '')
        subject = request.POST.get('subject', '')
        message = request.POST.get('message', '')
        privacy_agreement = request.POST.get('privacy_agreement')

        # Validate required fields
        if not all([name, email, subject_category, subject, message, privacy_agreement]):
            logger.warning(f"Incomplete contact form submission from {email}")
            messages.error(request, 'Please fill all necessary fields')
            return render(request, 'contacts.html')

        # Prepare emails
        email_subject = f"[MysteryRun Contact] {subject}"
        email_body = f"""
New message from Contact Form MysteryRun

From: {name}
Email: {email}
Category: {subject_category}
Subject: {subject}

Message:
{message}
        """

        try:
            # Send to support team
            send_mail(
                subject=email_subject,
                message=email_body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[settings.CONTACT_EMAIL],
                fail_silently=False,
            )

            # Send confirmation to user
            confirmation_subject = "Thank you for contacting MysteryRun"
            confirmation_body = f"""
Hello {name},

Thank you for reaching out to MysteryRun! We have received your message and will get back to you as soon as possible.

Your message details:
Subject: {subject}
Category: {subject_category}

We typically respond within 24-48 hours. If your inquiry is urgent, please mention it in your message.

Best regards,
MysteryRun Team

---
This is an automated confirmation email. Please do not reply to this email.
            """

            send_mail(
                subject=confirmation_subject,
                message=confirmation_body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[email],
                fail_silently=True,
            )

            logger.info(f"Contact form submitted successfully by {email} - {subject}")
            messages.success(request, 'Thank you for your message! We will respond as soon as possible.')
            return redirect('contacts')

        except Exception as e:
            logger.error(f"Contact form email error: {e}")
            messages.error(request, 'Error sending message. Please try again.')
            return render(request, 'contacts.html')

    return render(request, 'contacts.html')