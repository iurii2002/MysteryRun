from django import template

register = template.Library()

@register.filter
def is_provider_connected(user, provider_id):
    return user.socialaccount_set.filter(provider=provider_id).exists()