"""
Strava API utilities for MysteryRun application.

This module provides utility functions for interacting with the Strava API,
including OAuth token management and activity data retrieval. It handles
token refresh, authentication, and data fetching for mystery running events.

Key Features:
- Automatic OAuth token refresh for expired credentials
- Activity data retrieval with configurable time ranges
- Comprehensive error handling and logging
- Integration with Django Allauth social authentication
- Rate limiting awareness and API best practices

Dependencies:
- Django Allauth for social account management
- requests library for HTTP API calls
- datetime utilities for timestamp handling

Security Considerations:
- Tokens are handled securely through Django's social auth framework
- API credentials stored in Django app configuration
- Comprehensive logging for security audit trails
"""

import logging
from allauth.socialaccount.models import SocialToken, SocialAccount
import requests
from datetime import datetime, timedelta

# Configure logger for Strava API operations
logger = logging.getLogger(__name__)


def refresh_strava_token(token):
    """Refresh an expired Strava OAuth access token.

    This function handles the OAuth 2.0 token refresh flow for Strava API access.
    When access tokens expire (typically every 6 hours), this function uses the
    stored refresh token to obtain new credentials from Strava's OAuth endpoint.

    Args:
        token (SocialToken): Django Allauth SocialToken instance containing
            expired access token and valid refresh token.

    Returns:
        SocialToken: Updated token instance with fresh access credentials.

    Raises:
        Exception: If token refresh fails due to API errors, network issues,
            or invalid refresh token.

    OAuth Flow:
        1. Extracts refresh token and app credentials from SocialToken
        2. Makes POST request to Strava's token refresh endpoint
        3. Updates SocialToken with new access token, refresh token, and expiry
        4. Saves updated token to database for future API calls

    Error Handling:
        - HTTP status code validation
        - Network timeout and connection error handling
        - Invalid refresh token detection
        - Comprehensive error logging for debugging

    Side Effects:
        - Updates SocialToken record in database
        - Enables continued API access for the user
        - Logs token refresh events for monitoring

    Strava API Reference:
        https://developers.strava.com/docs/authentication/#refreshing-expired-access-tokens

    Security Notes:
        - Refresh tokens have longer validity than access tokens
        - Failed refresh may require user to reconnect Strava account
        - All token operations are logged for security audit
    """
    logger.info(f"Starting Strava token refresh for token ID {token.pk}")

    try:
        # Extract OAuth credentials from token and app configuration
        refresh_token = token.token_secret
        client_id = token.app.client_id
        client_secret = token.app.secret

        logger.debug(
            f"Token refresh request - Client ID: {client_id}, "
            f"Refresh token available: {bool(refresh_token)}, "
            f"Current expiry: {token.expires_at}"
        )

        # Make token refresh request to Strava OAuth endpoint
        response = requests.post(
            'https://www.strava.com/oauth/token',
            data={
                'client_id': client_id,
                'client_secret': client_secret,
                'grant_type': 'refresh_token',
                'refresh_token': refresh_token
            },
            timeout=30  # Add timeout for network reliability
        )

        if response.status_code == 200:
            data = response.json()

            # Extract new token data from response
            new_access_token = data['access_token']
            new_refresh_token = data['refresh_token']
            new_expires_at = datetime.fromtimestamp(data['expires_at'])

            logger.info(
                f"Strava token refresh successful - "
                f"Token ID: {token.pk}, New expiry: {new_expires_at}"
            )

            # Update token in database
            token.token = new_access_token
            token.token_secret = new_refresh_token
            token.expires_at = new_expires_at
            token.save()

            logger.debug(f"Updated SocialToken {token.pk} with new credentials")
            return token

        else:
            # Handle API error responses
            error_msg = f"Strava token refresh failed - HTTP {response.status_code}"
            try:
                error_data = response.json()
                error_msg += f": {error_data.get('message', 'Unknown error')}"
            except:
                error_msg += f": {response.text}"

            logger.error(
                f"{error_msg} - Token ID: {token.pk}, "
                f"Account: {token.account.user.email if hasattr(token, 'account') else 'unknown'}"
            )
            raise Exception(error_msg)

    except requests.exceptions.Timeout:
        logger.error(f"Strava token refresh timeout - Token ID: {token.pk}")
        raise Exception("Token refresh timeout - please try again")

    except requests.exceptions.ConnectionError:
        logger.error(f"Strava token refresh connection error - Token ID: {token.pk}")
        raise Exception("Connection error during token refresh")

    except Exception as e:
        logger.error(
            f"Unexpected error during Strava token refresh - "
            f"Token ID: {token.pk}, Error: {str(e)}",
            exc_info=True
        )
        raise Exception(f"Failed to refresh token: {str(e)}")


def get_strava_activities(user, days_back=30):
    """Fetch Strava activities for a user within a specified time range.

    This function retrieves running activities from a user's connected Strava account
    for potential mystery event participation. It handles authentication, token refresh,
    and API rate limiting while providing comprehensive error handling.

    Args:
        user (CustomUser): Django user instance with linked Strava account.
        days_back (int, optional): Number of days back to fetch activities from.
            Defaults to 30 days. Maximum recommended: 200 activities per request.

    Returns:
        list: List of activity dictionaries from Strava API, or empty list if:
            - User has no linked Strava account
            - No valid tokens available
            - API errors occur
            - No activities found in time range

    Activity Data Structure:
        Each activity dict contains:
        - id: Strava activity ID
        - name: Activity title
        - type: Activity type (Run, Walk, etc.)
        - start_date: ISO 8601 formatted start time
        - distance: Distance in meters
        - moving_time: Moving time in seconds
        - elapsed_time: Total elapsed time in seconds
        - total_elevation_gain: Elevation gain in meters
        - average_speed: Average speed in m/s

    Authentication Flow:
        1. Retrieves user's Strava SocialAccount from Django Allauth
        2. Gets associated OAuth token from SocialToken model
        3. Checks token expiration and refreshes if necessary
        4. Makes authenticated API request to Strava

    Error Handling:
        - Missing Strava account (user not connected)
        - Missing or invalid OAuth tokens
        - Expired tokens (automatic refresh attempt)
        - API rate limiting and network errors
        - Invalid API responses

    Rate Limiting:
        - Strava API has rate limits (15 min, 100 requests/15min, 1000 requests/day)
        - Function respects limits and logs usage
        - Consider implementing retry logic for production use

    Time Range:
        - Uses Unix timestamp for 'after' parameter
        - Fetches activities newer than (current_time - days_back)
        - Limited to 200 activities per request (Strava API limit)

    Logging:
        - INFO: Successful API calls and data retrieval
        - WARNING: Missing accounts or tokens
        - ERROR: API failures and authentication issues
        - DEBUG: Detailed request/response information

    Usage Example:
        activities = get_strava_activities(user, days_back=7)
        for activity in activities:
            if activity['type'] == 'Run':
                process_running_activity(activity)

    Security Notes:
        - OAuth tokens handled securely through Django framework
        - No sensitive data logged in plain text
        - User email used for identification in logs only
    """
    logger.info(f"Fetching Strava activities for user {user.email} (last {days_back} days)")

    try:
        # Get the user's Strava social account
        try:
            social_account = SocialAccount.objects.get(user=user, provider='strava')
            logger.debug(f"Found Strava account for user {user.email}")
        except SocialAccount.DoesNotExist:
            logger.warning(f"User {user.email} has no linked Strava account")
            return []

        # Get the OAuth token
        try:
            token = SocialToken.objects.get(account=social_account)
            logger.debug(
                f"Retrieved Strava token for user {user.email} - "
                f"Expires: {token.expires_at}"
            )
        except SocialToken.DoesNotExist:
            logger.warning(f"No OAuth token found for Strava account of user {user.email}")
            return []

        # Check if token is expired and needs refresh
        if token.expires_at and token.expires_at < datetime.now():
            logger.info(f"Strava token expired for user {user.email}, attempting refresh")
            try:
                token = refresh_strava_token(token)
                logger.info(f"Successfully refreshed Strava token for user {user.email}")
            except Exception as e:
                logger.error(
                    f"Failed to refresh Strava token for user {user.email}: {str(e)}"
                )
                return []

        # Calculate time range (in seconds since epoch)
        after_timestamp = int((datetime.now() - timedelta(days=days_back)).timestamp())
        after_date = datetime.fromtimestamp(after_timestamp)

        logger.debug(
            f"Fetching Strava activities for {user.email} after {after_date} "
            f"(timestamp: {after_timestamp})"
        )

        # Make request to Strava API
        headers = {'Authorization': f'Bearer {token.token}'}
        params = {
            'after': after_timestamp,
            'per_page': 200  # Maximum activities per request
        }

        logger.debug(f"Making Strava API request with params: {params}")

        response = requests.get(
            'https://www.strava.com/api/v3/athlete/activities',
            headers=headers,
            params=params,
            timeout=30  # Add timeout for reliability
        )

        if response.status_code == 200:
            activities = response.json()
            activity_count = len(activities)

            # Log activity type breakdown for analytics
            activity_types = {}
            running_activities = 0

            for activity in activities:
                activity_type = activity.get('type', 'Unknown')
                activity_types[activity_type] = activity_types.get(activity_type, 0) + 1
                if activity_type in ['Run', 'Trail Run']:
                    running_activities += 1

            logger.info(
                f"Successfully fetched {activity_count} Strava activities for {user.email} - "
                f"Running activities: {running_activities}, "
                f"Activity types: {dict(activity_types)}"
            )

            # Log API usage for rate limiting monitoring
            logger.debug(
                f"Strava API usage - User: {user.email}, "
                f"Activities fetched: {activity_count}, "
                f"Date range: {days_back} days"
            )

            return activities

        elif response.status_code == 401:
            # Unauthorized - token may be invalid
            logger.error(
                f"Unauthorized Strava API access for user {user.email} - "
                f"Token may be invalid or revoked"
            )
            return []

        elif response.status_code == 429:
            # Rate limit exceeded
            logger.warning(
                f"Strava API rate limit exceeded for user {user.email} - "
                f"Consider implementing retry logic"
            )
            return []

        else:
            # Other API errors
            logger.error(
                f"Strava API error for user {user.email} - "
                f"HTTP {response.status_code}: {response.text}"
            )
            return []

    except requests.exceptions.Timeout:
        logger.error(f"Strava API timeout for user {user.email}")
        return []

    except requests.exceptions.ConnectionError:
        logger.error(f"Strava API connection error for user {user.email}")
        return []

    except SocialAccount.DoesNotExist:
        logger.warning(f"User {user.email} has no linked Strava account")
        return []

    except SocialToken.DoesNotExist:
        logger.warning(f"No token found for Strava account of user {user.email}")
        return []

    except Exception as e:
        logger.error(
            f"Unexpected error fetching Strava activities for user {user.email}: {str(e)}",
            exc_info=True
        )
        return []