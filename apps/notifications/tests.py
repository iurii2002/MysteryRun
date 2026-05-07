# tests/test_notifications_views.py

import json
from unittest.mock import patch, Mock
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.conf import settings
from django.core import mail

from apps.notifications.models import NotificationSettings
from apps.notifications.forms import NotificationSettingsForm

User = get_user_model()


class NotificationSettingsViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='username1',
            email='test@example.com',
            password='testpass123'
        )
        self.url = reverse('notifications:notifications')  # Adjust URL name as needed

    def test_redirect_if_not_logged_in(self):
        """Test that non-authenticated users are redirected to login"""
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_get_notification_settings_creates_default(self):
        """Test GET request creates default notification settings if none exist"""
        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'notification')

        # Check that notification settings were created
        settings_obj = NotificationSettings.objects.get(user=self.user)
        self.assertTrue(settings_obj.email_enabled)

    def test_get_notification_settings_existing(self):
        """Test GET request with existing notification settings"""
        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '123456789'
        notification_settings.telegram_enabled = True
        notification_settings.save()

        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'notification')
        self.assertTrue(response.context['telegram_connected'])

    def test_post_valid_form(self):
        """Test POST request with valid form data"""
        self.client.force_login(self.user)

        data = {
            'email_enabled': True,
            'telegram_enabled': False,
            'sms_enabled': False,
            'whatsapp_enabled': False
        }

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 302)  # Redirect after successful save

        # Check that settings were updated
        settings_obj = NotificationSettings.objects.get(user=self.user)
        self.assertTrue(settings_obj.email_enabled)
        self.assertFalse(settings_obj.telegram_enabled)

    def test_post_invalid_form(self):
        """Test POST request with invalid form data"""
        self.client.force_login(self.user)

        with patch.object(NotificationSettingsForm, 'is_valid', return_value=False):
            with patch.object(NotificationSettingsForm, 'non_field_errors', return_value=['Test error']):
                response = self.client.post(self.url, {})

                messages = list(get_messages(response.wsgi_request))
                self.assertTrue(any('Test error' in str(m) for m in messages))


class TestNotificationViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='username2',
            email='test@example.com',
            password='testpass123'
        )
        self.url = reverse('notifications:test_notification')

    def test_redirect_if_not_logged_in(self):
        """Test that non-authenticated users are redirected"""
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_get_without_telegram_connected(self):
        """Test GET request when Telegram is not connected"""
        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)  # Redirect to notifications
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('Telegram is not connected' in str(m) for m in messages))

    def test_get_with_telegram_connected(self):
        """Test GET request when Telegram is connected (shows confirmation page)"""
        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '123456789'
        notification_settings.telegram_enabled = True
        notification_settings.save()

        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sending to your connected Telegram account')

class DisconnectTelegramViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='username6',
            email='test@example.com',
            password='testpass123'
        )
        self.url = reverse('notifications:disconnect_telegram')  # Adjust URL name as needed

    def test_redirect_if_not_logged_in(self):
        """Test that non-authenticated users are redirected"""
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_get_without_telegram_connected(self):
        """Test GET request when Telegram is not connected"""
        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)  # Redirect to notifications
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('Telegram is not connected' in str(m) for m in messages))

    def test_get_with_telegram_connected(self):
        """Test GET request when Telegram is connected (shows confirmation page)"""
        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '123456789'
        notification_settings.telegram_enabled = True
        notification_settings.save()

        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Yes, Disconnect Telegram')
        self.assertContains(response, '123456789')

    def test_post_successful_disconnect(self):
        """Test successful Telegram disconnection"""
        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '123456789'
        notification_settings.telegram_enabled = True
        notification_settings.save()

        self.client.force_login(self.user)
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 302)  # Redirect after success

        # Check that Telegram was disconnected
        notification_settings.refresh_from_db()
        self.assertFalse(notification_settings.telegram_enabled)
        self.assertIsNone(notification_settings.telegram_chat_id)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('Telegram has been disconnected' in str(m) for m in messages))

    def test_post_disconnect_exception_handling(self):
        """Test exception handling in disconnect view"""
        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '123456789'
        notification_settings.telegram_enabled = True
        notification_settings.save()

        self.client.force_login(self.user)

        with patch('apps.notifications.models.NotificationSettings.save',
                   side_effect=Exception("Database error")):
            response = self.client.post(self.url)

            messages = list(get_messages(response.wsgi_request))
            self.assertTrue(any('Failed to disconnect Telegram' in str(m) for m in messages))


class ContactViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.url = reverse('contacts')

    def test_get_contact_page(self):
        """Test GET request to contact page"""
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'contacts.html')

    def test_post_valid_contact_form(self):
        """Test POST request with valid contact form data"""
        data = {
            'name': 'John Doe',
            'email': 'john@example.com',
            'subject_category': 'General',
            'subject': 'Test Subject',
            'message': 'This is a test message.',
            'privacy_agreement': 'on'
        }

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 302)  # Redirect after success

        # Check that emails were sent
        self.assertEqual(len(mail.outbox), 2)  # One to admin, one confirmation to user

        # Check admin email
        admin_email = mail.outbox[0]
        self.assertIn('[MysteryRun Contact]', admin_email.subject)
        self.assertIn('John Doe', admin_email.body)
        self.assertIn('john@example.com', admin_email.body)

        # Check confirmation email
        confirmation_email = mail.outbox[1]
        self.assertIn('Thank you for contacting', confirmation_email.subject)
        self.assertEqual(confirmation_email.to, ['john@example.com'])

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('Thank you for your message' in str(m) for m in messages))

    def test_post_missing_required_fields(self):
        """Test POST request with missing required fields"""
        data = {
            'name': 'John Doe',
            'email': 'john@example.com',
            # Missing subject_category, subject, message, privacy_agreement
        }

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 200)  # Re-render form
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('Please fill all necessary fields' in str(m) for m in messages))

        # No emails should be sent
        self.assertEqual(len(mail.outbox), 0)

    def test_post_missing_privacy_agreement(self):
        """Test POST request without privacy agreement"""
        data = {
            'name': 'John Doe',
            'email': 'john@example.com',
            'subject_category': 'General',
            'subject': 'Test Subject',
            'message': 'This is a test message.',
            # privacy_agreement not included
        }

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 200)
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('Please fill all necessary fields' in str(m) for m in messages))

    def test_post_empty_strings_treated_as_missing(self):
        """Test that empty strings are treated as missing fields"""
        data = {
            'name': '',
            'email': 'john@example.com',
            'subject_category': 'General',
            'subject': 'Test Subject',
            'message': 'This is a test message.',
            'privacy_agreement': 'on'
        }

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 200)
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('Please fill all necessary fields' in str(m) for m in messages))


class NotificationViewsCSRFTest(TestCase):
    """Test CSRF protection on protected views"""

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.user = User.objects.create_user(
            username='username5',
            email='test@example.com',
            password='testpass123'
        )

    def test_connect_telegram_csrf_required(self):
        """Test that connect_telegram view requires CSRF token"""
        self.client.force_login(self.user)

        # Try POST without CSRF token
        response = self.client.post(
            reverse('notifications:connect_telegram'),
            {'chat_id': '123456789'}
        )
        self.assertEqual(response.status_code, 403)  # CSRF failure

    def test_test_notification_csrf_required(self):
        """Test that test_notification view requires CSRF token"""
        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '123456789'
        notification_settings.telegram_enabled = True
        notification_settings.save()

        self.client.force_login(self.user)

        # Try POST without CSRF token
        response = self.client.post(reverse('notifications:test_notification'))
        self.assertEqual(response.status_code, 403)  # CSRF failure

    def test_disconnect_telegram_csrf_required(self):
        """Test that disconnect_telegram view requires CSRF token"""
        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '123456789'
        notification_settings.telegram_enabled = True
        notification_settings.save()

        self.client.force_login(self.user)

        # Try POST without CSRF token
        response = self.client.post(reverse('notifications:disconnect_telegram'))
        self.assertEqual(response.status_code, 403)  # CSRF failure


class NotificationViewsIntegrationTest(TestCase):
    """Integration tests for notification views workflow"""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='username4',
            email='test@example.com',
            password='testpass123'
        )
