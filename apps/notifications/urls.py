# apps/users/urls.py
from django.urls import path
from . import views

app_name = 'notifications'

urlpatterns = [
    path('', views.notification_settings_view, name='notifications'),
    path('connect_telegram/', views.connect_telegram, name='connect_telegram'),
    path('disconnect_telegram/', views.disconnect_telegram, name='disconnect_telegram'),
    path('test_telegram/', views.test_tg_notification, name='test_notification'),
    path('email_preferences/', views.email_preferences_view, name='email_preferences'),
    path('unsubscribe-nonessential/', views.unsubscribe_nonessential_view, name='unsubscribe_nonessential'),
]
