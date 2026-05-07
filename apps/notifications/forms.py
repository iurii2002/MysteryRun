"""
Django forms for MysteryRun notification system.

This module contains form classes for managing user notification preferences
in the mystery running application. Users can configure multiple notification
channels including email, SMS, WhatsApp, and Telegram to receive updates
about mystery event triggers, results, and other important communications.
"""

# apps/notifications/forms.py
from django import forms
from .models import NotificationSettings


class NotificationSettingsForm(forms.ModelForm):
    """Form for users to configure their notification preferences across multiple channels.

    This form allows users to enable/disable different notification methods and
    provide required contact information for each channel. Includes validation
    to ensure required fields are provided when specific notification types are enabled.

    Supported Notification Channels:
        - Email: Uses user's account email address
        - SMS: Requires phone number validation
        - WhatsApp: Requires phone number (uses Twilio WhatsApp API)
        - Telegram: Requires chat ID for bot messaging

    Form Fields:
        - email_enabled: Enable email notifications
        - sms_enabled: Enable SMS text notifications
        - whatsapp_enabled: Enable WhatsApp messaging
        - telegram_enabled: Enable Telegram bot notifications
        - phone_number: Phone number for SMS/WhatsApp (international format)
        - telegram_chat_id: Telegram chat ID for bot messaging

    Validation Rules:
        - Phone number required if SMS or WhatsApp enabled
        - Telegram chat ID required if Telegram notifications enabled
        - Cross-field validation ensures consistent configuration

    Widget Configuration:
        - Bootstrap form-control classes for styling
        - Placeholder text for user guidance
        - Checkbox styling for boolean fields

    Usage Context:
        Used in user account settings to configure how they receive notifications
        about mystery event triggers, result verification, and other updates.

    Meta:
        model: NotificationSettings
        fields: All user-configurable notification settings
    """

    class Meta:
        model = NotificationSettings
        fields = ['email_enabled', 'telegram_enabled', 'whatsapp_enabled', 'sms_enabled', 'phone_number',
                  'telegram_chat_id']
        widgets = {
            'phone_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '+1234567890'
            }),
            'telegram_chat_id': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Your Chat ID',
            }),

            'email_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'telegram_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'whatsapp_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'sms_enabled': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean(self):
        """Perform cross-field validation for notification settings.

        Validates that required contact information is provided when specific
        notification channels are enabled. Ensures data consistency and prevents
        configuration errors that would cause notification delivery failures.

        Returns:
            dict: The cleaned and validated form data.

        Raises:
            ValidationError: If required fields are missing for enabled notification types.

        Validation Logic:
            1. Phone Number Validation:
               - Required if WhatsApp or SMS notifications are enabled
               - Must be provided in international format (e.g., +1234567890)

            2. Telegram Validation:
               - Chat ID required if Telegram notifications are enabled
               - Chat ID obtained by messaging the bot and retrieving user ID

        Error Messages:
            - Clear user-friendly messages explaining what information is needed
            - Specific guidance for each notification channel requirement

        Business Rules:
            - Users can have multiple notification channels enabled simultaneously
            - At least one piece of contact info required for any enabled channel
            - Email notifications use the user's account email (no additional validation needed)

        Note:
            This validation prevents runtime errors when the notification system
            attempts to send messages through improperly configured channels.
        """
        cleaned_data = super().clean()

        # Get current values from the instance if not in cleaned_data
        telegram_enabled = cleaned_data.get('telegram_enabled')
        telegram_chat_id = cleaned_data.get('telegram_chat_id')

        # If telegram is enabled but chat_id is missing from form data,
        # try to get it from the existing instance
        if telegram_enabled and not telegram_chat_id and self.instance.telegram_chat_id:
            telegram_chat_id = self.instance.telegram_chat_id
            cleaned_data['telegram_chat_id'] = telegram_chat_id

        # Phone number validation
        whatsapp_enabled = cleaned_data.get('whatsapp_enabled')
        sms_enabled = cleaned_data.get('sms_enabled')
        phone_number = cleaned_data.get('phone_number')

        if (whatsapp_enabled or sms_enabled) and not phone_number and self.instance:
            phone_number = self.instance.phone_number
            cleaned_data['phone_number'] = phone_number

        if (whatsapp_enabled or sms_enabled) and not phone_number:
            raise forms.ValidationError('Phone number is required for WhatsApp and SMS notifications')

        # Telegram validation
        if telegram_enabled and not telegram_chat_id:
            raise forms.ValidationError('Telegram chat ID is required for Telegram notifications')

        return cleaned_data