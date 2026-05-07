"""
Django signals for MysteryRun user and social account management.

This module handles Django Allauth social account signals to maintain synchronization
between Django's social authentication system and the custom StravaAccount model.
It ensures that Strava connections are properly managed throughout the user lifecycle
and provides comprehensive logging for debugging and monitoring.

Key Features:
- Automatic StravaAccount creation/update on social account connection
- Token synchronization between Allauth and custom models
- Account migration when users reconnect existing Strava accounts
- Comprehensive error handling and logging for debugging
- Clean account removal when social accounts are disconnected

Signal Handlers:
- social_account_added: Creates/updates StravaAccount on connection
- social_account_updated: Handles account updates (placeholder for future logic)
- social_account_removed: Cleans up StravaAccount on disconnection
- SocialToken post_save: Syncs token updates for OAuth refresh flows

Integration:
- Works with Django Allauth for social authentication
- Maintains custom StravaAccount model for API operations
- Supports Strava webhook functionality through dedicated account records
"""

import logging

from django.dispatch import receiver
from django.db.models.signals import post_save, pre_delete
from allauth.socialaccount.signals import (
    social_account_added,
    social_account_updated,
    social_account_removed,
    pre_social_login
)
from allauth.socialaccount.models import SocialAccount, SocialToken
from .models import StravaAccount
from datetime import datetime
from django.utils import timezone

# Configure logger for user signal operations
logger = logging.getLogger(__name__)


@receiver(social_account_added)
def create_or_update_strava_account_on_add(sender, request, sociallogin, **kwargs):
    """Handle Strava account connection and StravaAccount model synchronization.

    This signal handler triggers when a user connects their Strava account through
    Django Allauth. It creates or updates the corresponding StravaAccount record
    with OAuth tokens and athlete information for API operations and webhooks.

    Args:
        sender: The signal sender (not used).
        request (HttpRequest): The HTTP request object during social login.
        sociallogin (SocialLogin): Allauth social login object containing account data.
        **kwargs: Additional keyword arguments from the signal.

    Business Logic:
        1. Extracts Strava athlete ID and OAuth tokens from social login
        2. Checks if StravaAccount already exists for this athlete ID
        3. Handles account migration if athlete was previously connected to different user
        4. Creates new StravaAccount or updates existing one with fresh tokens
        5. Maintains data consistency between Allauth and custom models

        IMPORTANT This is an explicit action and does not get called for the creation of a socialaccount.
        IMPORTANT Creation of a socialaccount handled in sync_strava_token_on_update

    Account Migration:
        When a Strava account is connected to a new user, the existing StravaAccount
        is transferred to the new user rather than creating duplicates. This handles
        cases where users create multiple accounts or reconnect after deletion.

    Token Management:
        - access_token: OAuth access token for API calls
        - refresh_token: OAuth refresh token for token renewal
        - token_expires_at: Expiration timestamp for access token
        - athlete_id: Strava athlete ID for webhook identification

    Error Handling:
        Comprehensive exception handling ensures social login continues even if
        StravaAccount creation fails. Errors are logged but don't block user flow.

    Side Effects:
        - Creates or updates StravaAccount record in database
        - May transfer existing StravaAccount to new user
        - Enables Strava webhook processing for the user
        - Allows automatic activity import functionality

    Logging:
        - INFO: Successful account creation/update operations
        - WARNING: Account migration events and data inconsistencies
        - ERROR: Failed operations and unexpected exceptions
    """
    # Only process Strava accounts
    if sociallogin.account.provider != 'strava':
        logger.debug(f"Ignoring non-Strava social account: {sociallogin.account.provider}")
        return

    athlete_id = sociallogin.account.extra_data.get('id', 'n/a')
    user_email = sociallogin.user.email if sociallogin.user else 'unknown'
    try:
        # Extract Strava-specific data from social login

        access_token = sociallogin.token.token
        refresh_token = sociallogin.token.token_secret
        expires_at = sociallogin.token.expires_at

        logger.info(
            f"Processing Strava account connection for user {user_email} - "
            f"Athlete ID: {athlete_id}, Token expires: {expires_at}"
        )

        # Check if this athlete ID is already connected to a different user
        existing_strava_account = StravaAccount.objects.filter(athlete_id=athlete_id).first()

        if existing_strava_account and existing_strava_account.user != sociallogin.user:
            # Handle account migration - athlete switching to new user account
            old_user_email = existing_strava_account.user.email

            logger.warning(
                f"Strava athlete {athlete_id} migration detected - "
                f"Moving from user {old_user_email} to {user_email}"
            )

            existing_strava_account.user = sociallogin.user
            existing_strava_account.access_token = access_token
            existing_strava_account.refresh_token = refresh_token or existing_strava_account.refresh_token
            existing_strava_account.token_expires_at = expires_at or existing_strava_account.token_expires_at
            existing_strava_account.save()

            logger.info(
                f"Successfully migrated StravaAccount for athlete {athlete_id} "
                f"from {old_user_email} to {user_email}"
            )

        else:
            # Create new or update existing StravaAccount for this user
            strava_account, created = StravaAccount.objects.update_or_create(
                user=sociallogin.user,
                defaults={
                    'athlete_id': athlete_id,
                    'access_token': access_token,
                    'refresh_token': refresh_token or '',
                    'token_expires_at': expires_at or timezone.now()
                }
            )

            if created:
                logger.info(
                    f"Created new StravaAccount for user {user_email} - "
                    f"Athlete ID: {athlete_id}, Token expires: {expires_at}"
                )
            else:
                logger.info(
                    f"Updated existing StravaAccount for user {user_email} - "
                    f"Athlete ID: {athlete_id}, Token expires: {expires_at}"
                )

    except Exception as e:
        # Log error but don't break social login flow
        logger.error(
            f"Failed to create/update StravaAccount for user {user_email} - "
            f"Athlete ID: {athlete_id}, Error: {str(e)}",
            exc_info=True
        )


@receiver(social_account_updated)
def update_strava_account(sender, request, sociallogin, **kwargs):
    """Handle Strava account updates and potential account conflicts.

    This signal handler is triggered when a social account is updated through
    Django Allauth. Currently serves as a placeholder for future logic to handle
    complex scenarios like account merging or conflict resolution.

    Args:
        sender: The signal sender (not used).
        request (HttpRequest): The HTTP request object during social update.
        sociallogin (SocialLogin): Allauth social login object with updated data.
        **kwargs: Additional keyword arguments from the signal.

    Future Use Cases:
        - Handle account merging when users have multiple profiles
        - Resolve conflicts when same Strava account used by different users
        - Update athlete data when Strava profile information changes
        - Implement account verification and validation logic

    Current Implementation:
        Placeholder implementation that logs the event but takes no action.
        This allows for future expansion without breaking existing functionality.

    Logging:
        Currently logs basic update events for monitoring purposes.
    """
    # Only process Strava accounts
    if sociallogin.account.provider != 'strava':
        return

    athlete_id = sociallogin.account.extra_data.get('id')
    user_email = sociallogin.user.email if sociallogin.user else 'unknown'

    logger.info(
        f"Strava account update detected for user {user_email} - "
        f"Athlete ID: {athlete_id} (no action taken - placeholder implementation)"
    )

    # Placeholder for future logic when handling account updates
    # Potential use cases:
    # - Account conflict resolution
    # - Profile data synchronization
    # - Account verification updates
    pass


@receiver(social_account_removed)
def delete_strava_account_on_remove(sender, request, socialaccount, **kwargs):
    """Clean up StravaAccount when user disconnects their Strava social account.

    This signal handler triggers when a user removes their Strava connection
    through Django Allauth. It ensures proper cleanup of the corresponding
    StravaAccount record and related data.

    Args:
        sender: The signal sender (not used).
        request (HttpRequest): The HTTP request object during disconnection.
        socialaccount (SocialAccount): The social account being removed.
        **kwargs: Additional keyword arguments from the signal.

    Cleanup Process:
        1. Identifies the StravaAccount associated with the removed social account
        2. Deletes the StravaAccount record to prevent orphaned data
        3. Logs the removal for audit trail and debugging
        4. Handles cases where StravaAccount doesn't exist gracefully

    Side Effects:
        - Removes StravaAccount record from database
        - Disables Strava webhook processing for the user
        - Stops automatic activity import functionality
        - May trigger cascading deletes for related StravaActivity records

    Privacy Considerations:
        Users may disconnect Strava accounts for privacy reasons. This handler
        respects that choice by cleaning up all related data promptly.

    Error Handling:
        Graceful error handling ensures disconnection process continues even
        if StravaAccount cleanup fails. Errors are logged for investigation.

    Logging:
        - INFO: Successful account removal and cleanup
        - WARNING: Attempted removal of non-existent accounts
        - ERROR: Failed cleanup operations
    """
    # Only process Strava accounts
    if socialaccount.provider != 'strava':
        logger.debug(f"Ignoring non-Strava social account removal: {socialaccount.provider}")
        return

    athlete_id = socialaccount.extra_data.get('id', 'n/a')
    user_email = socialaccount.user.email if socialaccount.user else 'unknown'

    try:
        logger.info(
            f"Processing Strava account removal for user {user_email} - "
            f"Athlete ID: {athlete_id}"
        )

        # Find and delete the corresponding StravaAccount
        strava_account = StravaAccount.objects.filter(
            athlete_id=athlete_id,
            user=socialaccount.user
        ).first()

        if strava_account:
            # Log account details before deletion for audit trail
            logger.info(
                f"Deleting StravaAccount for user {user_email} - "
                f"Athlete ID: {athlete_id}, Token expires: {strava_account.token_expires_at}"
            )

            strava_account.delete()

            logger.info(
                f"Successfully deleted StravaAccount for user {user_email} - "
                f"Athlete ID: {athlete_id}"
            )
        else:
            # Account not found - may have been already deleted or never created
            logger.warning(
                f"StravaAccount not found for removal - "
                f"User: {user_email}, Athlete ID: {athlete_id}"
            )

    except Exception as e:
        # Log error but don't break disconnection flow
        logger.error(
            f"Failed to delete StravaAccount for user {user_email} - "
            f"Athlete ID: {athlete_id}, Error: {str(e)}",
            exc_info=True
        )


@receiver(post_save, sender=SocialToken)
def sync_strava_token_on_update(sender, instance, created, **kwargs):
    """Synchronize StravaAccount when Django Allauth tokens are refreshed.

    This signal handler ensures that StravaAccount records stay synchronized
    with Django Allauth's SocialToken model when OAuth tokens are refreshed.
    This is critical for maintaining valid API access as Strava tokens expire.

    Args:
        sender: The SocialToken model class.
        instance (SocialToken): The token instance that was saved.
        created (bool): True if this is a new token, False if updated.
        **kwargs: Additional keyword arguments from the signal.

    Synchronization Process:
        1. Identifies if the token belongs to a Strava social account
        2. Finds the corresponding StravaAccount record
        3. Compares token values and expiration times
        4. Updates StravaAccount with new token data if changed
        5. Uses selective field updates for database efficiency

    Token Refresh Flow:
        When Strava access tokens expire (typically every 6 hours), Django Allauth
        automatically refreshes them using the refresh token. This handler ensures
        the custom StravaAccount model receives the updated tokens for API calls.

    Database Efficiency:
        Uses update_fields parameter to only update changed fields, reducing
        database overhead and preventing unnecessary model save operations.

    Error Handling:
        Handles cases where StravaAccount doesn't exist (edge case) and logs
        the discrepancy for investigation. Token refresh continues normally.

    Side Effects:
        - Updates StravaAccount token fields with fresh OAuth credentials
        - Extends API access capability for webhook and activity operations
        - Maintains synchronization between Allauth and custom models

    Logging:
        - INFO: Successful token synchronization with updated fields
        - WARNING: Missing StravaAccount for token update
        - ERROR: Failed synchronization operations
        - DEBUG: Token comparison and field change detection
    """
    # Only process tokens for social accounts (not regular auth tokens)

    social_account = instance.account

    # Only process Strava accounts
    if social_account.provider != 'strava':
        logger.debug(f"Ignoring token update for non-Strava account: {social_account.provider}")
        return

    athlete_id = social_account.extra_data.get('id', 'n/a')
    user_email = social_account.user.email if social_account.user else 'unknown'

    try:
        logger.info(
            f"Processing Strava token update for user {user_email} - "
            f"Athlete ID: {athlete_id}, Created: {created}, "
            f"Token expires: {instance.expires_at}"
        )

        try:
            # Find the corresponding StravaAccount
            strava_account = StravaAccount.objects.get(
                user=social_account.user,
                athlete_id=athlete_id
            )

            # Track which fields need updating
            updated_fields = []

            # Check and update access token
            if instance.token != strava_account.access_token:
                logger.debug(
                    f"Access token changed for athlete {athlete_id} - "
                    f"Old expires: {strava_account.token_expires_at}, "
                    f"New expires: {instance.expires_at}"
                )
                strava_account.access_token = instance.token
                updated_fields.append('access_token')

            # Check and update refresh token if provided
            if instance.token_secret and instance.token_secret != strava_account.refresh_token:
                logger.debug(f"Refresh token updated for athlete {athlete_id}")
                strava_account.refresh_token = instance.token_secret
                updated_fields.append('refresh_token')

            # Check and update expiration time
            if instance.expires_at and instance.expires_at != strava_account.token_expires_at:
                logger.debug(
                    f"Token expiration updated for athlete {athlete_id} - "
                    f"Old: {strava_account.token_expires_at}, New: {instance.expires_at}"
                )
                strava_account.token_expires_at = instance.expires_at
                updated_fields.append('token_expires_at')

            # Save only if there are changes (database efficiency)
            if updated_fields:
                strava_account.save(update_fields=updated_fields)
                logger.info(
                    f"Successfully synchronized StravaAccount for user {user_email} - "
                    f"Athlete ID: {athlete_id}, Updated fields: {', '.join(updated_fields)}"
                )
            else:
                logger.info(
                    f"No synchronization needed for StravaAccount - "
                    f"User: {user_email}, Athlete ID: {athlete_id}"
                )

        except StravaAccount.DoesNotExist:
            if created:
                logger.info('Creating account based on Strava third-party connection. Will need to create StravaAccount')
            else:
                # This shouldn't happen in normal flow but handle gracefully
                logger.warning(
                    f"StravaAccount not found for token synchronization - "
                    f"User: {user_email}, Athlete ID: {athlete_id}. "
                    f"Account may have been manually deleted or never created."
                )

    except Exception as e:
        # Log error but don't break token refresh flow
        logger.error(
            f"Failed to synchronize Strava token update - "
            f"Token ID: {instance.pk}, Error: {str(e)}",
            exc_info=True
        )
