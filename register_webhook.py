# this file is used to register strava webhook to receive activity details

import os
import django
import logging

# Set up Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysteryrun.settings')
django.setup()

from django.conf import settings
from apps.runs.utils import register_webhook, view_webhook_subscriptions, delete_webhook

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def setup_webhook():
    """
    Set up a webhook with Strava.
    """
    # First, check if we already have a webhook subscription
    existing_subscriptions = view_webhook_subscriptions()

    if existing_subscriptions and len(existing_subscriptions) > 0:
        logger.info("Existing webhook subscriptions found:")
        for sub in existing_subscriptions:
            logger.info(f"ID: {sub['id']}, Callback: {sub['callback_url']}")

        # You can decide to delete the existing webhook and create a new one
        # or just use the existing one
        proceed = input("Delete existing webhook(s) and create a new one? (y/n): ")

        if proceed.lower() == 'y':
            for sub in existing_subscriptions:
                logger.info(f"Deleting webhook subscription ID: {sub['id']}")
                delete_webhook(sub['id'])
        else:
            logger.info("Using existing webhook(s). No changes made.")
            return

    # Build the callback URL
    # Make sure this URL is publicly accessible. For development, you can use ngrok.
    base_url = input("Enter the base URL for your application (e.g., https://your-app.com): ")
    callback_url = f"{base_url}/webhook/strava"

    logger.info(f"Registering webhook with callback URL: {callback_url}")

    # Register the webhook
    result = register_webhook(callback_url)

    if result:
        logger.info(f"Webhook registered successfully with ID: {result['id']}")
    else:
        logger.error("Failed to register webhook.")


if __name__ == "__main__":
    setup_webhook()