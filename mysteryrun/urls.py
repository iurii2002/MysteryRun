"""
URL configuration for mysteryrun project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.views.generic import TemplateView
from django.http import HttpResponse
from django.views.decorators.cache import cache_page

from allauth.account.decorators import secure_admin_login
from apps.runs.views import webhook_callback as strava_webhook_callback, home_view
from apps.notifications.views import contact_view as contact_view

@cache_page(60 * 60 * 24)  # Cache for 24 hours
def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /accounts/",
        "Disallow: /webhook/",
        "Disallow: /media/private/",
        "Allow: /",
        "Allow: /events/",
        "Allow: /faq/",
        "Allow: /contacts/",
        "",
        f"Sitemap: {request.scheme}://{request.get_host()}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")

admin.autodiscover()
admin.site.login = secure_admin_login(admin.site.login)

urlpatterns = [
    path('admin/', admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path('accounts/', include('apps.users.urls')),
    path('accounts/notifications/', include('apps.notifications.urls')),
    path('events/', include('apps.runs.urls')),
    path('faq/', TemplateView.as_view(template_name="faq.html"), name='faq'),
    path('contacts/', contact_view, name='contacts'),
    path('robots.txt', robots_txt, name='robots_txt'),
    path('images/logo', TemplateView.as_view(template_name="logo.html"), name='logo'),
    path('068560b2157bfb985395fee9a70caf50.html', TemplateView.as_view(template_name="twilio.html"), name='twillio'),
    path('', home_view, name='home'),

    # strava_webhook
    path('webhook/strava', strava_webhook_callback, name='strava_webhook_callback'),
]
