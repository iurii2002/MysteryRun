"""
Strava Webhook Management Utilities for MysteryRun Application.

This module provides utility functions for managing Strava API webhook subscriptions
that enable real-time activity updates from connected user accounts. When users
connect their Strava accounts, webhooks allow the application to automatically
import new running activities for mystery event participation.

Key Features:
- Register new webhook subscriptions with Strava
- View existing webhook subscriptions
- Delete webhook subscriptions when no longer needed
- Comprehensive error handling and logging

Strava Webhook Flow:
1. Application registers webhook with Strava API
2. Strava sends verification challenge to callback URL
3. Application responds with verify_token to confirm subscription
4. Strava sends activity updates to callback URL when users create new activities
5. Application processes updates to create UserActivity records automatically

Dependencies:
- Django settings must include STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET, STRAVA_VERIFY_TOKEN
- Callback URL must be publicly accessible for Strava to reach
- SSL/HTTPS required for production webhook endpoints
"""

import requests
from django.conf import settings
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def register_webhook(callback_url):
    """Register a new webhook subscription with the Strava API.

    Creates a webhook subscription that will receive real-time notifications
    when users create new activities on Strava. This enables automatic import
    of running activities for mystery event participation tracking.

    Args:
        callback_url (str): The publicly accessible URL where Strava will send
            webhook notifications. Must be HTTPS in production and able to handle
            both GET (verification) and POST (activity updates) requests.

    Returns:
        dict or None: Subscription data from Strava API on success, None on failure.
            Success response includes subscription ID and other metadata.

    Raises:
        No exceptions raised - all errors are caught and logged.

    Example:
        >>> subscription = register_webhook('https://myapp.com/webhook/strava')
        >>> if subscription:
        ...     print(f"Webhook registered with ID: {subscription['id']}")

    Note:
        - Requires valid STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET, and STRAVA_VERIFY_TOKEN in settings
        - Callback URL must respond to Strava's verification challenge during registration
        - Strava limits the number of webhook subscriptions per application
        - Registration will fail if callback URL is not accessible or doesn't respond correctly
    """
    try:
        response = requests.post(
            "https://www.strava.com/api/v3/push_subscriptions",
            data={
                'client_id': settings.STRAVA_CLIENT_ID,
                'client_secret': settings.STRAVA_CLIENT_SECRET,
                'callback_url': callback_url,
                'verify_token': settings.STRAVA_VERIFY_TOKEN
            }
        )

        if response.status_code == 201:
            subscription_data = response.json()
            logger.info(f"Webhook registered successfully: {subscription_data}")
            return subscription_data
        else:
            logger.error(f"Failed to register webhook: {response.status_code} - {response.text}")
            return None

    except Exception as e:
        logger.error(f"Error registering webhook: {str(e)}")
        return None


def view_webhook_subscriptions():
    """Retrieve all current webhook subscriptions for this application.

    Fetches a list of all active webhook subscriptions associated with the
    application's Strava API credentials. Useful for monitoring subscription
    status and managing webhook lifecycle.

    Returns:
        list or None: List of subscription objects from Strava API on success,
            None on failure. Each subscription object contains ID, callback URL,
            creation date, and other metadata.

    Raises:
        No exceptions raised - all errors are caught and logged.

    Example:
        >>> subscriptions = view_webhook_subscriptions()
        >>> if subscriptions:
        ...     for sub in subscriptions:
        ...         print(f"Subscription {sub['id']}: {sub['callback_url']}")

    Note:
        - Returns empty list if no subscriptions exist
        - Requires valid STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET in settings
        - Useful for debugging webhook issues and subscription management
    """
    try:
        response = requests.get(
            "https://www.strava.com/api/v3/push_subscriptions",
            params={
                'client_id': settings.STRAVA_CLIENT_ID,
                'client_secret': settings.STRAVA_CLIENT_SECRET
            }
        )

        if response.status_code == 200:
            return response.json()
        else:
            logger.error(f"Failed to get webhook subscriptions: {response.status_code} - {response.text}")
            return None

    except Exception as e:
        logger.error(f"Error getting webhook subscriptions: {str(e)}")
        return None


def delete_webhook(subscription_id):
    """Delete a specific webhook subscription from Strava.

    Removes a webhook subscription by its ID, stopping all future webhook
    notifications for that subscription. This is useful for cleanup when
    changing webhook URLs or when webhooks are no longer needed.

    Args:
        subscription_id (int or str): The unique ID of the webhook subscription
            to delete, as returned by register_webhook or view_webhook_subscriptions.

    Returns:
        bool: True if deletion was successful, False otherwise.

    Raises:
        No exceptions raised - all errors are caught and logged.

    Example:
        >>> success = delete_webhook(12345)
        >>> if success:
        ...     print("Webhook subscription deleted successfully")
        ... else:
        ...     print("Failed to delete webhook subscription")

    Note:
        - Requires valid STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET in settings
        - Once deleted, the subscription cannot be recovered
        - Strava will immediately stop sending notifications to the callback URL
        - Use view_webhook_subscriptions() to find subscription IDs
    """
    try:
        response = requests.delete(
            f"https://www.strava.com/api/v3/push_subscriptions/{subscription_id}",
            params={
                'client_id': settings.STRAVA_CLIENT_ID,
                'client_secret': settings.STRAVA_CLIENT_SECRET
            }
        )

        if response.status_code == 204:
            logger.info(f"Webhook deleted successfully: {subscription_id}")
            return True
        else:
            logger.error(f"Failed to delete webhook: {response.status_code} - {response.text}")
            return False

    except Exception as e:
        logger.error(f"Error deleting webhook: {str(e)}")
        return False