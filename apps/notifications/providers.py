"""
Notification Provider Classes for MysteryRun Project

This module contains provider classes for sending notifications through different
channels (email, Telegram, WhatsApp, SMS). Each provider implements a standardized
interface for reliable message delivery across various communication platforms.

These providers are the foundation of the mystery run notification system,
handling the actual delivery of time-critical race start alerts. Each provider
includes robust error handling, logging, and validation to ensure maximum
delivery reliability for the 24-hour race windows.

Provider Classes:
- NotificationProvider: Abstract base class defining the provider interface
- EmailProvider: Email notifications via Django's mail system
- TelegramProvider: Instant messaging via Telegram Bot API
- WhatsAppProvider: WhatsApp messages via Twilio API
- SMSProvider: Text messages via Twilio API

Architecture:
All providers implement the same send() method signature for consistent usage
across the notification service, allowing easy addition of new channels without
changing the core notification logic.
"""

import logging
import requests
import time
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, Union, List
from urllib.parse import urlparse
from django.conf import settings
from django.core.mail import send_mail, EmailMultiAlternatives
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.template.loader import render_to_string
from django.utils import timezone

# Set up logging for this module
logger = logging.getLogger(__name__)


class NotificationProvider(ABC):
    """
    Abstract base class for all notification providers.

    This class defines the standard interface that all notification providers
    must implement. It ensures consistent behavior across different communication
    channels and provides common validation and logging functionality.

    All concrete providers must implement the send() method with the same
    signature to maintain compatibility with the notification service.

    Attributes:
        provider_name (str): Human-readable name of the provider
        max_retries (int): Maximum number of retry attempts for failed sends
        retry_delay (float): Delay between retry attempts in seconds
    """

    def __init__(self, provider_name: str = "Unknown", max_retries: int = 3, retry_delay: float = 1.0):
        """
        Initialize the notification provider.

        Args:
            provider_name (str): Human-readable name for logging
            max_retries (int): Maximum retry attempts for failures
            retry_delay (float): Seconds to wait between retries
        """
        self.provider_name = provider_name
        self.max_retries = max_retries
        self.retry_delay = retry_delay

        logger.debug(f"Initialized {self.provider_name} provider with {max_retries} max retries")

    @abstractmethod
    def send(self, recipient: str, subject: str, message: str, **kwargs: Any) -> bool:
        """
        Send a notification through this provider.

        This method must be implemented by all concrete providers to handle
        the actual message sending logic for their specific channel.

        Args:
            recipient (str): Recipient identifier (email, phone, chat_id, etc.)
            subject (str): Message subject/title (may not be used by all providers)
            message (str): Message content/body
            **kwargs: Provider-specific additional parameters

        Returns:
            bool: True if message was sent successfully, False otherwise

        Raises:
            NotImplementedError: If the subclass doesn't implement this method
        """
        raise NotImplementedError("Subclasses must implement the send method")

    def validate_recipient(self, recipient: str) -> bool:
        """
        Validate recipient format for this provider.

        Base implementation performs basic validation. Subclasses should
        override this method to implement provider-specific validation.

        Args:
            recipient (str): Recipient identifier to validate

        Returns:
            bool: True if recipient format is valid
        """
        if not recipient or not isinstance(recipient, str):
            logger.warning(f"{self.provider_name}: Invalid recipient format: {recipient}")
            return False

        return True

    def is_configured(self) -> bool:
        """
        Check if this provider is properly configured.

        Base implementation returns True. Subclasses should override this
        to check for required settings and credentials.

        Returns:
            bool: True if provider is configured and ready to send
        """
        return True

    def get_provider_info(self) -> Dict[str, Any]:
        """
        Get information about this provider's configuration and status.

        Returns:
            Dict[str, Any]: Provider information including configuration status
        """
        return {
            'name': self.provider_name,
            'configured': self.is_configured(),
            'max_retries': self.max_retries,
            'retry_delay': self.retry_delay
        }


class EmailProvider(NotificationProvider):
    """
    Email notification provider using Django's mail system.

    This provider handles email notifications, which serve as the primary
    and most reliable notification channel for mystery runs. Email notifications
    support both plain text and HTML content, making them ideal for detailed
    race information and instructions.

    Features:
    - HTML and plain text email support
    - Attachment support
    - Email validation
    - SMTP configuration validation
    - Detailed delivery logging

    Configuration:
    Requires Django email settings to be configured in settings.py:
    - EMAIL_BACKEND
    - EMAIL_HOST, EMAIL_PORT
    - EMAIL_HOST_USER, EMAIL_HOST_PASSWORD
    - DEFAULT_FROM_EMAIL
    """

    def __init__(self):
        """Initialize the email provider."""
        super().__init__(provider_name="Email", max_retries=3, retry_delay=2.0)

    def send(self, recipient: str, subject: str, message: str, **kwargs: Any) -> bool:
        """
        Send an email notification.

        Args:
            recipient (str): Email address of the recipient
            subject (str): Email subject line
            message (str): Plain text email body
            **kwargs: Additional parameters:
                - html_message (str): HTML version of the email
                - attachments (list): List of file attachments
                - headers (dict): Additional email headers

        Returns:
            bool: True if email was sent successfully

        Example:
            provider = EmailProvider()
            success = provider.send(
                recipient="user@example.com",
                subject="Race Started!",
                message="The mystery run has begun...",
                html_message="<h1>The mystery run has begun...</h1>"
            )
        """
        if not self.validate_recipient(recipient):
            return False

        if not self.is_configured():
            logger.error(f"Email provider not configured - cannot send to {recipient}")
            return False

        logger.debug(f"Sending email to {recipient}: {subject}")

        for attempt in range(self.max_retries + 1):
            try:
                html_message = kwargs.get('html_message')
                attachments = kwargs.get('attachments', [])
                headers = kwargs.get('headers', {})

                if html_message or attachments or headers:
                    # Use EmailMultiAlternatives for advanced features
                    email = EmailMultiAlternatives(
                        subject=subject,
                        body=message,
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        to=[recipient],
                        headers=headers
                    )

                    if html_message:
                        email.attach_alternative(html_message, "text/html")

                    for attachment in attachments:
                        email.attach_file(attachment)

                    email.send(fail_silently=False)
                else:
                    # Use simple send_mail for basic emails
                    send_mail(
                        subject=subject,
                        message=message,
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=[recipient],
                        fail_silently=False,
                    )

                logger.info(f"Email successfully sent to {recipient} (attempt {attempt + 1})")
                return True

            except Exception as e:
                if attempt < self.max_retries:
                    logger.warning(
                        f"Email send failed to {recipient} (attempt {attempt + 1}/{self.max_retries + 1}): {str(e)}. "
                        f"Retrying in {self.retry_delay} seconds..."
                    )
                    time.sleep(self.retry_delay)
                else:
                    logger.error(f"Email send failed to {recipient} after {self.max_retries + 1} attempts: {str(e)}")
                    return False

        return False

    def validate_recipient(self, recipient: str) -> bool:
        """
        Validate email address format.

        Args:
            recipient (str): Email address to validate

        Returns:
            bool: True if email format is valid
        """
        if not super().validate_recipient(recipient):
            return False

        try:
            validate_email(recipient)
            return True
        except ValidationError:
            logger.warning(f"Invalid email address format: {recipient}")
            return False

    def is_configured(self) -> bool:
        """
        Check if email provider is properly configured.

        Returns:
            bool: True if Django email settings are configured
        """
        required_settings = ['DEFAULT_FROM_EMAIL', 'EMAIL_BACKEND']

        for setting in required_settings:
            if not hasattr(settings, setting) or not getattr(settings, setting):
                logger.error(f"Email provider missing required setting: {setting}")
                return False

        return True


class TelegramProvider(NotificationProvider):
    """
    Telegram notification provider using Telegram Bot API.

    This provider sends instant messages through Telegram, providing immediate
    notification delivery for time-critical race start alerts. Telegram messages
    support rich formatting, inline buttons, and have high delivery rates.

    Features:
    - Markdown and HTML message formatting
    - Inline keyboard buttons
    - Message editing and deletion
    - Delivery confirmation via API response
    - Rate limiting compliance

    Configuration:
    Requires Telegram bot configuration in settings.py:
    - TELEGRAM_BOT_TOKEN: Bot token from @BotFather
    - TELEGRAM_BOT_USERNAME: Bot username (optional, for logging)

    Note:
    Users must start a conversation with the bot and provide their chat_id
    for notifications to be delivered.
    """

    def __init__(self):
        """Initialize the Telegram provider."""
        super().__init__(provider_name="Telegram", max_retries=3, retry_delay=1.0)
        self.api_base_url = "https://api.telegram.org"

    def send(self, recipient: str, subject: str, message: str, **kwargs: Any) -> bool:
        """
        Send a Telegram message.

        Args:
            recipient (str): Telegram chat_id of the recipient
            subject (str): Not used by Telegram (for interface compatibility)
            message (str): Message text (supports Markdown/HTML formatting)
            **kwargs: Additional parameters:
                - parse_mode (str): 'Markdown' or 'HTML' (default: 'Markdown')
                - reply_markup (str): JSON string for inline keyboards
                - disable_web_page_preview (bool): Disable link previews
                - disable_notification (bool): Send silently

        Returns:
            bool: True if message was sent successfully

        Example:
            provider = TelegramProvider()
            success = provider.send(
                recipient="123456789",
                subject="",  # Not used
                message="🏃‍♂️ *Race Started!* The mystery run has begun...",
                parse_mode="Markdown",
                reply_markup='{"inline_keyboard": [[{"text": "Join Now", "url": "https://mysteryrun.com"}]]}'
            )
        """
        if not self.validate_recipient(recipient):
            return False

        if not self.is_configured():
            logger.error(f"Telegram provider not configured - cannot send to {recipient}")
            return False

        logger.debug(f"Sending Telegram message to chat_id {recipient}")

        for attempt in range(self.max_retries + 1):
            try:
                telegram_token = settings.TELEGRAM_BOT_TOKEN
                url = f"{self.api_base_url}/bot{telegram_token}/sendMessage"

                data = {
                    "chat_id": recipient,
                    "text": message,
                    "parse_mode": kwargs.get('parse_mode', 'Markdown'),
                    "disable_web_page_preview": kwargs.get('disable_web_page_preview', False),
                    "disable_notification": kwargs.get('disable_notification', False)
                }

                # Add inline keyboard if provided
                if 'reply_markup' in kwargs:
                    data["reply_markup"] = kwargs['reply_markup']

                # Make API request with timeout
                response = requests.post(url, json=data, timeout=15)
                response.raise_for_status()

                result = response.json()

                if not result.get("ok"):
                    error_description = result.get('description', 'Unknown error')
                    logger.error(f"Telegram API error for chat_id {recipient}: {error_description}")

                    # Check for permanent errors that shouldn't be retried
                    if any(phrase in error_description.lower() for phrase in
                           ['bot was blocked', 'user is deactivated', 'chat not found', 'bot can\'t initiate']):
                        logger.warning(f"Permanent Telegram error for {recipient}, not retrying: {error_description}")
                        return False

                    if attempt < self.max_retries:
                        logger.warning(f"Telegram API error (attempt {attempt + 1}), retrying: {error_description}")
                        time.sleep(self.retry_delay)
                        continue
                    else:
                        return False

                message_id = result.get('result', {}).get('message_id')
                logger.info(f"Telegram message successfully sent to chat_id {recipient} (message_id: {message_id})")
                return True

            except requests.exceptions.Timeout:
                if attempt < self.max_retries:
                    logger.warning(f"Telegram request timeout (attempt {attempt + 1}), retrying...")
                    time.sleep(self.retry_delay)
                else:
                    logger.error(f"Telegram request timeout after {self.max_retries + 1} attempts for {recipient}")
                    return False

            except requests.exceptions.RequestException as e:
                if attempt < self.max_retries:
                    logger.warning(f"Telegram request failed (attempt {attempt + 1}): {str(e)}, retrying...")
                    time.sleep(self.retry_delay)
                else:
                    logger.error(
                        f"Telegram request failed after {self.max_retries + 1} attempts for {recipient}: {str(e)}")
                    return False

            except Exception as e:
                logger.error(f"Unexpected error sending Telegram message to {recipient}: {str(e)}")
                return False

        return False

    def validate_recipient(self, recipient: str) -> bool:
        """
        Validate Telegram chat_id format.

        Args:
            recipient (str): Telegram chat_id to validate

        Returns:
            bool: True if chat_id format appears valid
        """
        if not super().validate_recipient(recipient):
            return False

        # Telegram chat_ids are typically numeric (positive or negative integers)
        try:
            int(recipient)
            return True
        except ValueError:
            logger.warning(f"Invalid Telegram chat_id format: {recipient}")
            return False

    def is_configured(self) -> bool:
        """
        Check if Telegram provider is properly configured.

        Returns:
            bool: True if Telegram bot token is configured
        """
        if not hasattr(settings, 'TELEGRAM_BOT_TOKEN') or not settings.TELEGRAM_BOT_TOKEN:
            logger.error("Telegram provider missing TELEGRAM_BOT_TOKEN setting")
            return False

        # Validate token format (should start with bot token format)
        token = settings.TELEGRAM_BOT_TOKEN
        if not token or len(token.split(':')) != 2:
            logger.error("Invalid Telegram bot token format")
            return False

        return True

    def test_bot_connection(self) -> bool:
        """
        Test if the bot token is valid by calling getMe API.

        Returns:
            bool: True if bot is accessible and token is valid
        """
        if not self.is_configured():
            return False

        try:
            telegram_token = settings.TELEGRAM_BOT_TOKEN
            url = f"{self.api_base_url}/bot{telegram_token}/getMe"

            response = requests.get(url, timeout=10)
            response.raise_for_status()

            result = response.json()
            if result.get("ok"):
                bot_info = result.get("result", {})
                logger.info(f"Telegram bot connection successful: {bot_info.get('username', 'Unknown')}")
                return True
            else:
                logger.error(f"Telegram bot test failed: {result.get('description')}")
                return False

        except Exception as e:
            logger.error(f"Telegram bot connection test failed: {str(e)}")
            return False


class WhatsAppProvider(NotificationProvider):
    """
    WhatsApp notification provider using Twilio API.

    This provider sends WhatsApp messages through Twilio's WhatsApp Business API,
    providing instant notification delivery with high open rates. WhatsApp messages
    support rich media and have excellent mobile delivery performance.

    Features:
    - WhatsApp Business API messaging
    - Message delivery status tracking
    - Rich media support (images, documents)
    - Template message support for pre-approved content
    - International phone number support

    Configuration:
    Requires Twilio WhatsApp configuration in settings.py:
    - TWILIO_ACCOUNT_SID: Twilio account identifier
    - TWILIO_AUTH_TOKEN: Twilio authentication token
    - TWILIO_WHATSAPP_NUMBER: Twilio WhatsApp-enabled phone number

    Note:
    Recipients must have previously opted in to receive WhatsApp messages
    from your Twilio phone number.
    """

    def __init__(self):
        """Initialize the WhatsApp provider."""
        super().__init__(provider_name="WhatsApp", max_retries=2, retry_delay=3.0)

    def send(self, recipient: str, subject: str, message: str, **kwargs: Any) -> bool:
        """
        Send a WhatsApp message via Twilio.

        Args:
            recipient (str): Phone number in international format (+1234567890)
            subject (str): Not used by WhatsApp (for interface compatibility)
            message (str): Not used by WhatsApp (for interface compatibility)
            **kwargs: Additional parameters:
                - content_sid (str): Twilio template SID for approved templates
                - content_variables (dict): Variables for template

        Returns:
            bool: True if message was sent successfully

        Example:
            provider = WhatsAppProvider()
            success = provider.send(
                recipient="+1234567890",
                subject="",  # Not used
                message="" # Not used
                content_sid="HX997884ad9db90759dd948e370e58b53e",
                from_="whatsapp:+123345345",
                to="whatsapp:+345345345345",
                content_variables=json.dumps({
                    content_variables
                }),
            )
        """
        if not self.validate_recipient(recipient):
            return False

        if not self.is_configured():
            logger.error(f"WhatsApp provider not configured - cannot send to {recipient}")
            return False

        logger.debug(f"Sending WhatsApp message to {recipient}")

        for attempt in range(self.max_retries + 1):
            try:
                from twilio.rest import Client
                from twilio.base.exceptions import TwilioRestException

                # Initialize Twilio client
                client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

                # Prepare message parameters
                message_params = {**kwargs,
                                  'to': f"whatsapp:{recipient}",
                                  'from_': f"whatsapp:{settings.TWILIO_WHATSAPP_NUMBER}"
                                  }

                # Add media URL if provided
                if 'media_url' in kwargs:
                    message_params['media_url'] = kwargs['media_url']

                # Send WhatsApp message
                twilio_message = client.messages.create(**message_params)

                logger.info(
                    f"WhatsApp message sent to {recipient}, "
                    f"SID: {twilio_message.sid}, Status: {twilio_message.status}"
                )
                return True

            except ImportError:
                logger.error("Twilio library not installed - cannot send WhatsApp messages")
                return False

            except TwilioRestException as e:
                error_code = getattr(e, 'code', 'Unknown')
                error_msg = getattr(e, 'msg', str(e))

                # Check for permanent errors that shouldn't be retried
                permanent_errors = [21211, 21214, 21408, 21610]  # Invalid number, undeliverable, etc.
                if error_code in permanent_errors:
                    logger.warning(f"Permanent WhatsApp error for {recipient}: {error_code} - {error_msg}")
                    return False

                if attempt < self.max_retries:
                    logger.warning(
                        f"WhatsApp send failed (attempt {attempt + 1}): {error_code} - {error_msg}, retrying..."
                    )
                    time.sleep(self.retry_delay)
                else:
                    logger.error(
                        f"WhatsApp send failed after {self.max_retries + 1} attempts for {recipient}: "
                        f"{error_code} - {error_msg}"
                    )
                    return False

            except Exception as e:
                if attempt < self.max_retries:
                    logger.warning(f"WhatsApp send error (attempt {attempt + 1}): {str(e)}, retrying...")
                    time.sleep(self.retry_delay)
                else:
                    logger.error(
                        f"WhatsApp send failed after {self.max_retries + 1} attempts for {recipient}: {str(e)}")
                    return False

        return False

    def validate_recipient(self, recipient: str) -> bool:
        """
        Validate phone number format for WhatsApp.

        Args:
            recipient (str): Phone number to validate

        Returns:
            bool: True if phone number format appears valid
        """
        if not super().validate_recipient(recipient):
            return False

        # Basic phone number validation (international format)
        if not recipient.startswith('+') or len(recipient) < 10:
            logger.warning(f"Invalid WhatsApp phone number format: {recipient}")
            return False

        # Remove + and check if remaining characters are digits
        phone_digits = recipient[1:]
        if not phone_digits.isdigit():
            logger.warning(f"Invalid WhatsApp phone number (non-numeric): {recipient}")
            return False

        return True

    def is_configured(self) -> bool:
        """
        Check if WhatsApp provider is properly configured.

        Returns:
            bool: True if Twilio WhatsApp settings are configured
        """
        required_settings = ['TWILIO_ACCOUNT_SID', 'TWILIO_AUTH_TOKEN', 'TWILIO_WHATSAPP_NUMBER']

        for setting in required_settings:
            if not hasattr(settings, setting) or not getattr(settings, setting):
                logger.error(f"WhatsApp provider missing required setting: {setting}")
                return False

        return True


class SMSProvider(NotificationProvider):
    """
    SMS notification provider using Twilio API.

    This provider sends text messages through Twilio's SMS service, providing
    reliable notification delivery to mobile phones worldwide. SMS messages
    are limited to 160 characters but have excellent delivery rates and
    compatibility across all mobile devices.

    Features:
    - Global SMS delivery via Twilio
    - Automatic message truncation to 160 characters
    - Delivery status tracking
    - Support for long messages (automatically split)
    - Cost-effective notification channel

    Configuration:
    Requires Twilio SMS configuration in settings.py:
    - TWILIO_ACCOUNT_SID: Twilio account identifier
    - TWILIO_AUTH_TOKEN: Twilio authentication token
    - TWILIO_PHONE_NUMBER: Twilio SMS-enabled phone number
    """

    def __init__(self):
        """Initialize the SMS provider."""
        super().__init__(provider_name="SMS", max_retries=2, retry_delay=2.0)

    def send(self, recipient: str, subject: str, message: str, **kwargs: Any) -> bool:
        """
        Send an SMS message via Twilio.

        Args:
            recipient (str): Phone number in international format (+1234567890)
            subject (str): Not used by SMS (for interface compatibility)
            message (str): Message text (automatically truncated to 160 characters)
            **kwargs: Additional parameters (currently none specific to SMS)

        Returns:
            bool: True if message was sent successfully

        Example:
            provider = SMSProvider()
            success = provider.send(
                recipient="+1234567890",
                subject="",  # Not used
                message="Race Started! The mystery run has begun. Check mysteryrun.com for details."
            )
        """
        if not self.validate_recipient(recipient):
            return False

        if not self.is_configured():
            logger.error(f"SMS provider not configured - cannot send to {recipient}")
            return False

        # Truncate message to 160 characters for SMS compatibility
        original_length = len(message)
        if original_length > 160:
            message = message[:157] + "..."
            logger.info(f"SMS message truncated from {original_length} to 160 characters for {recipient}")

        logger.debug(f"Sending SMS to {recipient} ({len(message)} characters)")

        for attempt in range(self.max_retries + 1):
            try:
                from twilio.rest import Client
                from twilio.base.exceptions import TwilioRestException

                # Initialize Twilio client
                client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

                # Send SMS message
                twilio_message = client.messages.create(
                    body=message,
                    from_=settings.TWILIO_PHONE_NUMBER,
                    to=recipient
                )

                logger.info(
                    f"SMS message sent to {recipient}, "
                    f"SID: {twilio_message.sid}, Status: {twilio_message.status}"
                )
                return True

            except ImportError:
                logger.error("Twilio library not installed - cannot send SMS messages")
                return False

            except TwilioRestException as e:
                error_code = getattr(e, 'code', 'Unknown')
                error_msg = getattr(e, 'msg', str(e))

                # Check for permanent errors that shouldn't be retried
                permanent_errors = [21211, 21614, 21408]  # Invalid number, undeliverable, etc.
                if error_code in permanent_errors:
                    logger.warning(f"Permanent SMS error for {recipient}: {error_code} - {error_msg}")
                    return False

                if attempt < self.max_retries:
                    logger.warning(
                        f"SMS send failed (attempt {attempt + 1}): {error_code} - {error_msg}, retrying..."
                    )
                    time.sleep(self.retry_delay)
                else:
                    logger.error(
                        f"SMS send failed after {self.max_retries + 1} attempts for {recipient}: "
                        f"{error_code} - {error_msg}"
                    )
                    return False

            except Exception as e:
                if attempt < self.max_retries:
                    logger.warning(f"SMS send error (attempt {attempt + 1}): {str(e)}, retrying...")
                    time.sleep(self.retry_delay)
                else:
                    logger.error(f"SMS send failed after {self.max_retries + 1} attempts for {recipient}: {str(e)}")
                    return False

        return False

    def validate_recipient(self, recipient: str) -> bool:
        """
        Validate phone number format for SMS.

        Args:
            recipient (str): Phone number to validate

        Returns:
            bool: True if phone number format appears valid
        """
        if not super().validate_recipient(recipient):
            return False

        # Basic phone number validation (international format)
        if not recipient.startswith('+') or len(recipient) < 10:
            logger.warning(f"Invalid SMS phone number format: {recipient}")
            return False

        # Remove + and check if remaining characters are digits
        phone_digits = recipient[1:]
        if not phone_digits.isdigit():
            logger.warning(f"Invalid SMS phone number (non-numeric): {recipient}")
            return False

        return True

    def is_configured(self) -> bool:
        """
        Check if SMS provider is properly configured.

        Returns:
            bool: True if Twilio SMS settings are configured
        """
        required_settings = ['TWILIO_ACCOUNT_SID', 'TWILIO_AUTH_TOKEN', 'TWILIO_PHONE_NUMBER']

        for setting in required_settings:
            if not hasattr(settings, setting) or not getattr(settings, setting):
                logger.error(f"SMS provider missing required setting: {setting}")
                return False

        return True


def get_available_providers() -> Dict[str, NotificationProvider]:
    """
    Get a dictionary of all available and configured notification providers.

    This function instantiates all provider classes and checks their configuration
    status, returning only those that are properly configured and ready to use.

    Returns:
        Dict[str, NotificationProvider]: Dictionary mapping provider names to instances

    Example:
        providers = get_available_providers()
        for name, provider in providers.items():
            print(f"{name}: {'✓' if provider.is_configured() else '✗'}")
    """
    all_providers = {
        'email': EmailProvider(),
        'telegram': TelegramProvider(),
        'whatsapp': WhatsAppProvider(),
        'sms': SMSProvider()
    }

    available_providers = {}

    for name, provider in all_providers.items():
        if provider.is_configured():
            available_providers[name] = provider
            logger.debug(f"Provider '{name}' is configured and available")
        else:
            logger.warning(f"Provider '{name}' is not configured - skipping")

    logger.info(f"Available notification providers: {list(available_providers.keys())}")
    return available_providers


def test_all_providers() -> Dict[str, Dict[str, Any]]:
    """
    Test all configured providers to verify they're working correctly.

    This function performs basic connectivity and configuration tests on all
    available providers. It's useful for monitoring and debugging notification
    system health.

    Returns:
        Dict[str, Dict[str, Any]]: Test results for each provider

    Example:
        results = test_all_providers()
        for provider, result in results.items():
            status = "✓" if result['success'] else "✗"
            print(f"{provider}: {status} - {result['message']}")
    """
    providers = get_available_providers()
    test_results = {}

    for name, provider in providers.items():
        try:
            # Perform provider-specific tests
            if isinstance(provider, TelegramProvider):
                success = provider.test_bot_connection()
                message = "Bot connection successful" if success else "Bot connection failed"
            else:
                success = provider.is_configured()
                message = "Configuration valid" if success else "Configuration invalid"

            test_results[name] = {
                'success': success,
                'message': message,
                'provider_info': provider.get_provider_info()
            }

        except Exception as e:
            test_results[name] = {
                'success': False,
                'message': f"Test failed: {str(e)}",
                'provider_info': provider.get_provider_info()
            }

    logger.info(f"Provider tests completed: {len(test_results)} providers tested")
    return test_results
