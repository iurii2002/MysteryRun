import logging
from django.utils import timezone
from .models import StravaAccount

logger = logging.getLogger(__name__)


def create_strava_account_for_user(user, social_account):
    """
    Create or update a StravaAccount for a user with their social account data.

    This function extracts authentication tokens and athlete information from a 
    social account (typically from django-allauth) and creates or updates the 
    corresponding StravaAccount record in the database.

    Args:
        user (User): Django User instance to associate with the Strava account
        social_account (SocialAccount): Django-allauth SocialAccount instance 
                                      containing Strava authentication data

    Returns:
        tuple: A tuple containing:
            - strava_account (StravaAccount): The created or updated StravaAccount instance
            - created (bool): True if a new account was created, False if existing was updated

    Raises:
        AttributeError: If social_account is missing required attributes
        ValueError: If required data is missing from social_account.extra_data
        DatabaseError: If database operation fails

    Example:
        >>> user = User.objects.get(id=1)
        >>> social_account = SocialAccount.objects.get(user=user, provider='strava')
        >>> strava_account, created = create_strava_account_for_user(user, social_account)
        >>> if created:
        ...     print(f"Created new Strava account for athlete {strava_account.athlete_id}")
        ... else:
        ...     print(f"Updated existing Strava account for athlete {strava_account.athlete_id}")
    """
    logger.info(f"Creating Strava account for user {user.email}")

    try:
        # Extract data from social account
        extra_data = social_account.extra_data
        athlete_id = extra_data.get('id')

        if not athlete_id:
            logger.error(f"Missing athlete ID in social account data for user {user.id}")
            raise ValueError("Athlete ID not found in social account extra_data")

        logger.debug(f"Processing Strava athlete ID: {athlete_id}")

        # Get the first social token (should be the most recent)
        token = social_account.socialtoken_set.first()

        if not token:
            logger.warning(f"No social token found for user {user.id}, creating account with empty tokens")
            access_token = ''
            refresh_token = ''
            token_expires_at = timezone.now()
        else:
            access_token = token.token
            refresh_token = token.token_secret
            token_expires_at = token.expires_at if token.expires_at else timezone.now()
            logger.debug(f"Token expires at: {token_expires_at}")

        # Create or update the StravaAccount
        strava_account, created = StravaAccount.objects.update_or_create(
            athlete_id=athlete_id,
            defaults={
                'user': user,
                'access_token': access_token,
                'refresh_token': refresh_token,
                'token_expires_at': token_expires_at,
            }
        )

        action = "Created" if created else "Updated"
        logger.info(f"{action} Strava account for user {user.id}, athlete ID: {athlete_id}")

        if created:
            logger.info(f"New Strava account created with ID: {strava_account.id}")
        else:
            logger.info(f"Existing Strava account updated with ID: {strava_account.id}")

        return strava_account, created

    except AttributeError as e:
        logger.error(f"Missing attribute in social_account for user {user.id}: {str(e)}")
        raise
    except ValueError as e:
        logger.error(f"Invalid data in social_account for user {user.id}: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error creating Strava account for user {user.id}: {str(e)}")
        raise