from django.contrib import admin
from .models import NotificationSettings, EmailPreference

@admin.register(NotificationSettings)
class NotificationSettingsAdmin(admin.ModelAdmin):
    list_display = ['user', 'email_enabled', 'email_notification_preferences', 'telegram_enabled', 'telegram_connected', 'phone_number']
    list_filter = ['email_enabled', 'telegram_enabled', 'whatsapp_enabled', 'sms_enabled']
    search_fields = ['user__email', 'phone_number']

    def telegram_connected(self, obj):
        return bool(obj.telegram_chat_id)

    telegram_connected.boolean = True


@admin.register(EmailPreference)
class EmailPreferenceAdmin(admin.ModelAdmin):
    list_display = ['name']
