"""
Django user models for MysteryRun application.

This module defines the custom user model and related authentication models
for the mystery running application. It extends Django's built-in user system
with additional profile fields and integrates with Strava for automatic
activity tracking and result submission.

Key Features:
- Custom user model with demographic fields for event analytics
- Strava account integration for automatic activity import
- Moderator permissions for result verification workflow
- International user support with country fields
- Comprehensive logging for user actions and Strava integrations
"""

import logging
from django.contrib.auth.models import AbstractUser
from django.db import models
from django_countries.fields import CountryField

# Configure logger for user-related operations
logger = logging.getLogger(__name__)


class CustomUser(AbstractUser):
    """Extended user model for mystery running event participants.

    This model extends Django's AbstractUser with additional fields needed
    for the mystery running application, including demographic information
    for event analytics and moderator permissions for result verification.

    Attributes:
        date_of_birth (DateField): User's birth date for age group analytics and
            age-restricted event eligibility. Optional field for privacy.
        gender (CharField): Gender identity with inclusive options. Used for
            gender-specific leaderboards and statistics. Includes privacy option.
        country (CountryField): User's country using django-countries for
            international participation tracking, localization, and regional analytics.
        is_moderator (BooleanField): Permission flag for result verification access,
            separate from Django's staff permissions for granular control.

    Gender Choices:
        - 'M': Man
        - 'W': Woman  
        - 'O': Other
        - 'P': Prefer not to disclose

    Usage in Mystery Running:
        - Demographic data enables age group leaderboards and event analytics
        - Country field supports international event participation and time zones
        - Moderator flag controls access to result verification dashboard
        - Birth date used for age group categorization in results

    Privacy Considerations:
        - All additional fields are optional (null=True, blank=True)
        - Gender includes "Prefer not to disclose" option
        - Date of birth is optional for privacy-conscious users

    Authentication:
        - Inherits all Django AbstractUser functionality (username, email, password)
        - Email is used as primary identifier in __str__ method
        - Supports standard Django authentication and permissions

    Related Models:
        - StravaAccount: One-to-one relationship for Strava integration
        - EventRegistration: Foreign key relationship for event participation
        - NotificationSettings: One-to-one relationship for communication preferences

    Meta:
        verbose_name: 'User' (singular form for admin interface)
        verbose_name_plural: 'Users' (plural form for admin interface)
    """

    date_of_birth = models.DateField(null=True, blank=True)
    GENDER_CHOICES = (
        ('M', 'Man'),
        ('W', 'Woman'),
        ('O', 'Other'),
        ('P', 'Prefer not to disclose'),
    )
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, null=True, blank=True)
    country = CountryField(blank_label='(select country)', null=True, blank=True)
    is_moderator = models.BooleanField(
        default=False,
        help_text='Designates whether the user can verify customer runs.'
    )

    def __str__(self):
        """Return string representation of the user.

        Returns:
            str: User's email address as primary identifier.

        Note:
            Uses email instead of username for better user recognition
            in admin interfaces and logging.
        """
        return self.email

    def save(self, *args, **kwargs):
        """Override save method to add logging for user creation and updates.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            - Logs user creation with demographic information
            - Logs moderator permission changes for security audit
            - Calls parent save method to persist changes

        Logging:
            - INFO level for user creation and profile updates
            - WARNING level for moderator permission changes
            - Includes user ID and relevant field changes
        """
        # Check if this is a new user
        is_new = self._state.adding

        # Track moderator permission changes for security audit
        moderator_changed = False
        if not is_new:
            try:
                old_instance = CustomUser.objects.get(pk=self.pk)
                if old_instance.is_moderator != self.is_moderator:
                    moderator_changed = True
            except CustomUser.DoesNotExist:
                pass

        # Call parent save method
        super().save(*args, **kwargs)

        # Log user creation
        if is_new:
            logger.info(
                f"New user created: {self.email} (ID: {self.pk}) - "
                f"Country: {self.country}, Gender: {self.get_gender_display() or 'Not specified'}"
            )

        # Log moderator permission changes
        if moderator_changed:
            logger.warning(
                f"Moderator permission changed for user {self.email} (ID: {self.pk}) - "
                f"Is Moderator: {self.is_moderator}"
            )

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'


class StravaAccount(models.Model):
    """Model representing a user's connected Strava account for activity import.

    This model stores Strava OAuth credentials and athlete information to enable
    automatic activity import for mystery event participation. While Django Allauth
    stores social tokens, this dedicated model provides clearer relationships
    and easier access to Strava-specific data.

    Attributes:
        user (OneToOneField): Link to CustomUser who owns this Strava account.
            Uses CASCADE deletion to remove Strava data when user is deleted.
        athlete_id (IntegerField): Unique Strava athlete ID for API calls.
            Used to identify the user in Strava webhooks and API responses.
        access_token (CharField): OAuth access token for Strava API calls.
            Required for fetching activity details and user data from Strava.
        refresh_token (CharField): OAuth refresh token for renewing access.
            Used to obtain new access tokens when current token expires.
        token_expires_at (DateTimeField): Expiration timestamp for access token.
            Used to determine when token refresh is needed before API calls.

    Relationship Design:
        - Separate from Django Allauth social tokens for clarity
        - Dedicated model enables direct StravaActivity foreign key relationships
        - Prepopulated during Strava OAuth connection process
        - Allows for Strava-specific methods and properties

    Token Management:
        - Access tokens typically expire every 6 hours
        - Refresh tokens have longer validity (weeks/months)
        - Token refresh handled automatically in webhook and API calls
        - Failed refresh may require user to reconnect Strava account

    Security Considerations:
        - Tokens are sensitive credentials requiring secure storage
        - Consider encryption for token fields in production
        - Regular token rotation through refresh process
        - Tokens deleted when user disconnects Strava account

    Usage in Mystery Running:
        - Enables automatic activity import from Strava
        - Webhook events use athlete_id to identify account owner
        - API calls use stored tokens to fetch detailed activity data
        - Connected status determines availability of Strava features

    Data Flow:
        1. User connects Strava account via OAuth
        2. StravaAccount created with tokens and athlete_id
        3. Webhooks deliver activity updates using athlete_id
        4. Activity details fetched using stored access_token
        5. StravaActivity records created and linked to this account

    Admin Interface:
        String representation shows athlete ID and username for easy identification
        in admin interface and debugging logs.
    """

    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE)
    athlete_id = models.IntegerField(unique=True)
    access_token = models.CharField(max_length=255)
    refresh_token = models.CharField(max_length=255)
    token_expires_at = models.DateTimeField()

    def __str__(self):
        """Return string representation of the Strava account.

        Returns:
            str: Formatted string with athlete ID and username for identification.

        Format:
            "Strava Account: {athlete_id} - {username}"

        Usage:
            Used in admin interface, logging, and debugging to identify
            which user account a Strava connection belongs to.
        """
        return f"Strava Account: {self.athlete_id} - {self.user.username}"

    def save(self, *args, **kwargs):
        """Override save method to add logging for Strava account operations.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            - Logs Strava account creation and token updates
            - Logs token expiration times for monitoring
            - Calls parent save method to persist changes

        Logging:
            - INFO level for account creation and token refresh
            - Includes athlete ID, user email, and token expiration
            - Helps monitor Strava integration health and usage
        """
        # Check if this is a new account
        is_new = self._state.adding

        # Call parent save method
        super().save(*args, **kwargs)

        # Log account creation or updates
        if is_new:
            logger.info(
                f"New Strava account connected: Athlete ID {self.athlete_id} "
                f"for user {self.user.email} (ID: {self.user.pk}) - "
                f"Token expires: {self.token_expires_at}"
            )
        else:
            logger.info(
                f"Strava account updated: Athlete ID {self.athlete_id} "
                f"for user {self.user.email} (ID: {self.user.pk}) - "
                f"Token expires: {self.token_expires_at}"
            )

    def delete(self, *args, **kwargs):
        """Override delete method to log Strava account disconnection.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            - Logs Strava account disconnection for audit trail
            - Calls parent delete method to remove record

        Logging:
            - INFO level for account disconnection
            - Includes athlete ID and user information
            - Important for tracking when users lose Strava integration
        """
        logger.info(
            f"Strava account disconnected: Athlete ID {self.athlete_id} "
            f"for user {self.user.email} (ID: {self.user.pk})"
        )

        # Call parent delete method
        super().delete(*args, **kwargs)