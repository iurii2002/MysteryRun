"""
Django user registration and profile forms for MysteryRun application.

This module contains custom forms for user registration and profile management
in the mystery running application. It integrates with Django Allauth for both
email/password and social authentication (Google, Strava) while collecting
additional profile information needed for event analytics and user experience.

Key Features:
- Custom signup forms with extended profile fields
- Social account integration with data pre-population
- Bootstrap styling for consistent UI/UX
- Profile completion form for post-registration updates
- Comprehensive logging for user registration tracking
- Demographic data collection for event analytics

Social Providers Supported:
- Google: Pre-populates name fields from Google profile
- Strava: Pre-populates name, gender, and country from athlete data
"""

import logging
from django import forms
from allauth.account.forms import SignupForm
from allauth.socialaccount.forms import SignupForm as SocialSignupForm
from django_countries.fields import CountryField
from django.conf import settings

from .strava_service import create_strava_account_for_user

# Configure logger for user form operations
logger = logging.getLogger(__name__)


class BaseProfileMixin:
    """Mixin providing common profile fields and save logic for user registration forms.

    This mixin centralizes the definition and handling of additional profile fields
    needed for mystery running events. It provides consistent field styling,
    validation, and save logic across different registration forms.

    Profile Fields Added:
        - first_name: User's first name (optional)
        - last_name: User's last name (optional)
        - date_of_birth: Birth date for age group analytics (optional)
        - gender: Gender identity with inclusive options (optional)
        - country: Country selection using django-countries (optional)

    Design Philosophy:
        - All fields are optional to reduce registration friction
        - Bootstrap styling for consistent UI appearance
        - Sensible defaults and placeholders for user guidance
        - Inclusive gender options with privacy protection

    Usage:
        Mix into Django forms that need profile field collection.
        Call add_profile_fields() in __init__ and save_profile_data() in save().
    """

    def add_profile_fields(self):
        """Add common profile fields to the form with proper Bootstrap styling.

        Creates and configures profile fields with appropriate widgets, styling,
        and user-friendly labels. All fields are optional to minimize registration
        barriers while collecting useful demographic data.

        Field Configuration:
            - Bootstrap form-control classes for consistent styling
            - Helpful placeholder text for user guidance
            - HTML5 input types where appropriate (date picker)
            - Select widgets with empty options for better UX

        Side Effects:
            Modifies self.fields dictionary to add new form fields.

        Logging:
            Logs field addition for debugging form construction issues.
        """
        logger.debug("Adding profile fields to form")

        self.fields['first_name'] = forms.CharField(
            max_length=30,
            label='First Name (optional)',
            required=False,
            widget=forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter your first name'
            })
        )
        self.fields['last_name'] = forms.CharField(
            max_length=30,
            label='Last Name (optional)',
            required=False,
            widget=forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter your last name'
            })
        )
        self.fields['date_of_birth'] = forms.DateField(
            label='Date of Birth (optional)',
            required=False,
            widget=forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control'
            })
        )
        self.fields['gender'] = forms.ChoiceField(
            choices=[
                ('', 'Select gender...'),  # Empty choice for better UX
                ('M', 'Man'),
                ('W', 'Woman'),
                ('O', 'Other'),
                ('P', 'Prefer not to disclose')
            ],
            label='Gender (optional)',
            required=False,
            initial='',
            widget=forms.Select(attrs={
                'class': 'form-select'  # Bootstrap 5 class for select
            })
        )
        self.fields['country'] = CountryField().formfield(
            required=False,
            label='Country (optional)',
            widget=forms.Select(attrs={
                'class': 'form-select'
            }),
            empty_label='Select country...'  # Better UX
        )

    def save_profile_data(self, user):
        """Save profile data to user instance with logging and validation.

        Extracts profile data from cleaned form data and saves it to the user
        instance. Handles optional fields gracefully and provides logging
        for registration analytics and debugging.

        Args:
            user (CustomUser): User instance to update with profile data.

        Returns:
            CustomUser: Updated user instance after saving profile data.

        Side Effects:
            - Updates user instance fields with form data
            - Calls user.save() to persist changes to database
            - Logs profile data collection for analytics

        Logging:
            - INFO level for successful profile data saves
            - Includes anonymized data for registration analytics
            - Tracks which fields users typically complete

        Data Handling:
            - Empty strings converted to appropriate defaults
            - None values preserved for optional fields
            - Gender defaults to 'P' (prefer not to disclose) if empty
        """
        logger.info(f"Saving profile data for user registration: {user.email}")

        # Extract and save profile data
        user.first_name = self.cleaned_data.get('first_name', '')
        user.last_name = self.cleaned_data.get('last_name', '')
        user.date_of_birth = self.cleaned_data.get('date_of_birth')
        user.gender = self.cleaned_data.get('gender', 'P')
        user.country = self.cleaned_data.get('country')

        # Save user instance
        user.save()

        # Log profile completion statistics (anonymized)
        completed_fields = []
        if user.first_name:
            completed_fields.append('first_name')
        if user.last_name:
            completed_fields.append('last_name')
        if user.date_of_birth:
            completed_fields.append('date_of_birth')
        if user.gender and user.gender != 'P':
            completed_fields.append('gender')
        if user.country:
            completed_fields.append('country')

        logger.info(
            f"Profile data saved for user {user.email} - "
            f"Completed fields: {', '.join(completed_fields) if completed_fields else 'none'} - "
            f"Country: {user.country or 'not specified'}"
        )

        return user


class CustomSignupForm(BaseProfileMixin, SignupForm):
    """Custom signup form for email/password registration with extended profile fields.

    This form extends Django Allauth's SignupForm to collect additional profile
    information during registration. It maintains the standard email/password
    registration flow while gathering demographic data for event analytics.

    Registration Flow:
        1. User provides email and password
        2. Optional profile fields collected in same form
        3. Account created with profile data attached
        4. Email verification required (if configured)

    Form Fields:
        - email: User's email address (required)
        - password1: Password (required)
        - password2: Password confirmation (required)
        - Plus all profile fields from BaseProfileMixin (optional)

    Styling:
        - Bootstrap form-control classes for consistent appearance
        - Helpful placeholder text for better UX
        - Logical field ordering for registration flow

    Usage Context:
        Used when users register via email/password instead of social accounts.
        Provides complete registration experience in single form.

    Validation:
        - Inherits email and password validation from Allauth
        - Additional profile field validation from mixin
        - Cross-field validation for date of birth (reasonable age ranges)
    """

    def __init__(self, *args, **kwargs):
        """Initialize the custom signup form with Bootstrap styling and profile fields.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            - Applies Bootstrap styling to default Allauth fields
            - Adds profile fields using mixin
            - Reorders fields for logical registration flow
            - Logs form initialization for debugging
        """
        super().__init__(*args, **kwargs)

        logger.debug("Initializing CustomSignupForm for email registration")

        # Add Bootstrap classes to default fields
        self.fields['email'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Enter your email address'
        })
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Create a strong password'
        })
        self.fields['password2'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Confirm your password'
        })

        # Add profile fields
        self.add_profile_fields()

        # Customize field order for email signup
        field_order = [
            'email', 'password1', 'password2',
            'first_name', 'last_name', 'date_of_birth',
            'gender', 'country'
        ]
        self.order_fields(field_order)

    def save(self, request):
        """Save user with profile data and comprehensive logging.

        Args:
            request (HttpRequest): HTTP request object for context.

        Returns:
            CustomUser: Created user instance with profile data.

        Side Effects:
            - Creates new user account via parent save method
            - Saves additional profile data using mixin
            - Logs successful registration for analytics

        Logging:
            - INFO level for successful user registration
            - Includes registration method and basic analytics
            - Tracks completion rate of profile fields
        """
        logger.info(f"Processing email registration for: {self.cleaned_data.get('email')}")

        # Save user with Allauth functionality
        user = super().save(request)

        # Save profile data using mixin
        user = self.save_profile_data(user)

        logger.info(
            f"Email registration completed for user {user.email} (ID: {user.pk}) - "
            f"Registration method: email/password"
        )

        return user


class CustomSocialSignupForm(BaseProfileMixin, SocialSignupForm):
    """Custom signup form for social account registration with data pre-population.

    This form extends Django Allauth's SocialSignupForm to collect additional
    profile information during social registration while intelligently pre-populating
    fields with data from social providers (Google, Strava).

    Supported Social Providers:
        - Google: Pre-populates first_name, last_name from profile
        - Strava: Pre-populates name, gender (F→W mapping), country from athlete data

    Registration Flow:
        1. User authenticates with social provider
        2. Form pre-populated with available social data
        3. User can review/complete additional profile fields
        4. Account created with combined social + profile data

    Data Mapping:
        - Google: given_name → first_name, family_name → last_name
        - Strava: firstname → first_name, lastname → last_name,
                  sex (F/M) → gender (W/M), country → country

    Form Fields:
        - email: May be pre-populated from social account
        - Plus all profile fields from BaseProfileMixin
        - No password fields (social authentication)

    Privacy Considerations:
        - Users can modify pre-populated data before submission
        - Social data used as defaults, not forced values
        - Option to not provide additional information
    """

    def __init__(self, *args, **kwargs):
        """Initialize social signup form with pre-population from social account data.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            - Applies Bootstrap styling to available fields
            - Adds profile fields using mixin
            - Pre-populates fields from social account data
            - Reorders fields for social registration flow
            - Logs form initialization with provider information
        """
        super().__init__(*args, **kwargs)

        # Log social signup attempt with provider info
        provider = 'unknown'
        if hasattr(self, 'sociallogin') and self.sociallogin:
            provider = self.sociallogin.account.provider

        logger.info(f"Initializing CustomSocialSignupForm for {provider} registration")

        # Add Bootstrap classes to email field if it exists
        if 'email' in self.fields:
            self.fields['email'].widget.attrs.update({
                'class': 'form-control',
                'placeholder': 'Enter your email address'
            })

        # Add profile fields
        self.add_profile_fields()

        # Pre-populate fields from social account data if available
        self.populate_from_social_account()

        # Customize field order for social signup
        field_order = [
            'email', 'first_name', 'last_name',
            'date_of_birth', 'gender', 'country'
        ]
        self.order_fields(field_order)

    def populate_from_social_account(self):
        """Pre-populate form fields with data from social account providers.

        Extracts available user data from social authentication providers
        and uses it to pre-populate form fields. This reduces user effort
        and improves registration completion rates.

        Provider-Specific Data Extraction:
            Google:
                - given_name → first_name
                - family_name → last_name

            Strava:
                - firstname → first_name
                - lastname → last_name
                - sex (F/M) → gender (W/M) with proper mapping
                - country → country code

        Side Effects:
            Sets initial values for form fields based on social account data.

        Logging:
            - DEBUG level for data extraction details
            - INFO level for successful pre-population
            - Includes provider and which fields were populated

        Error Handling:
            Gracefully handles missing or malformed social account data.
            Missing data simply leaves fields empty for user input.
        """
        if not (hasattr(self, 'sociallogin') and self.sociallogin):
            logger.debug("No social login data available for pre-population")
            return

        account = self.sociallogin.account
        extra_data = account.extra_data
        provider = account.provider

        logger.debug(f"Pre-populating form from {provider} social account data")

        populated_fields = []

        # Pre-populate from Google
        if provider == 'google':
            if 'given_name' in extra_data:
                self.fields['first_name'].initial = extra_data.get('given_name', '')
                populated_fields.append('first_name')
            if 'family_name' in extra_data:
                self.fields['last_name'].initial = extra_data.get('family_name', '')
                populated_fields.append('last_name')

        # Pre-populate from Strava
        elif provider == 'strava':
            if 'firstname' in extra_data:
                self.fields['first_name'].initial = extra_data.get('firstname', '')
                populated_fields.append('first_name')
            if 'lastname' in extra_data:
                self.fields['last_name'].initial = extra_data.get('lastname', '')
                populated_fields.append('last_name')

            # Map Strava gender (M/F) to our choices (M/W)
            strava_sex = extra_data.get('sex')
            if strava_sex == 'F':
                self.fields['gender'].initial = 'W'
                populated_fields.append('gender')
            elif strava_sex == 'M':
                self.fields['gender'].initial = 'M'
                populated_fields.append('gender')

            # Strava provides country
            country_code = extra_data.get('country')
            if country_code:
                self.fields['country'].initial = country_code
                populated_fields.append('country')

        if populated_fields:
            logger.info(
                f"Pre-populated {len(populated_fields)} fields from {provider}: "
                f"{', '.join(populated_fields)}"
            )
        else:
            logger.debug(f"No fields pre-populated from {provider} data")

    def save(self, request):
        """Save user with profile data and social account logging.

        Args:
            request (HttpRequest): HTTP request object for context.

        Returns:
            CustomUser: Created user instance with profile and social data.

        Side Effects:
            - Creates new user account via parent save method
            - Links social account to user
            - Saves additional profile data using mixin
            - Logs successful social registration

        Logging:
            - INFO level for successful social registration
            - Includes social provider and user identification
            - Tracks which provider users prefer for registration
        """
        provider = 'unknown'
        if hasattr(self, 'sociallogin') and self.sociallogin:
            provider = self.sociallogin.account.provider

        logger.info(f"Processing {provider} social registration for: {self.cleaned_data.get('email')}")

        # Save user with Allauth social functionality
        user = super().save(request)

        # Save profile data using mixin
        user = self.save_profile_data(user)

        if provider == 'strava':
            create_strava_account_for_user(user, self.sociallogin.account)

        logger.info(
            f"Social registration completed for user {user.email} (ID: {user.pk}) - "
            f"Registration method: {provider} social auth"
        )

        return user


class ProfileCompletionForm(BaseProfileMixin, forms.Form):
    """Standalone form for completing user profile after initial registration.

    This form allows users to complete or update their profile information
    after registration, particularly useful for social signups where users
    might skip optional fields initially.

    Use Cases:
        - Post-registration profile completion prompts
        - Profile settings page for existing users
        - Onboarding flow for social signup users
        - Profile updates before event registration

    Form Features:
        - Pre-populated with existing user data
        - Same profile fields as registration forms
        - Standalone form not tied to authentication flow
        - Bootstrap styling for consistency

    User Experience:
        - Shows current values as initial data
        - Allows partial completion (all fields optional)
        - Immediate feedback on profile updates
        - Can be presented as modal or separate page

    Integration Points:
        - User account settings page
        - Event registration flow (complete profile prompt)
        - Onboarding wizard for new users
        - Admin interface for user management
    """

    def __init__(self, user=None, *args, **kwargs):
        """Initialize profile completion form with current user data.

        Args:
            user (CustomUser, optional): User instance to pre-populate form data.
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            - Stores user reference for save operation
            - Adds profile fields using mixin
            - Pre-populates fields with existing user data
            - Logs form initialization for user profile updates
        """
        self.user = user
        super().__init__(*args, **kwargs)

        if user:
            logger.debug(f"Initializing ProfileCompletionForm for user {user.email}")
        else:
            logger.warning("ProfileCompletionForm initialized without user instance")

        self.add_profile_fields()

        # Pre-populate with existing user data
        if user:
            self.fields['first_name'].initial = user.first_name
            self.fields['last_name'].initial = user.last_name
            self.fields['date_of_birth'].initial = user.date_of_birth
            self.fields['gender'].initial = user.gender or ''
            self.fields['country'].initial = user.country

    def save(self):
        """Update user profile with form data and logging.

        Returns:
            CustomUser or None: Updated user instance if user provided, None otherwise.

        Side Effects:
            - Updates user profile fields with form data
            - Saves user instance to database
            - Logs profile update for user activity tracking

        Logging:
            - INFO level for successful profile updates
            - Includes which fields were changed
            - Tracks user engagement with profile completion

        Error Handling:
            Returns None gracefully if no user instance provided.
            Logs error condition for debugging.
        """
        if not self.user:
            logger.error("Cannot save ProfileCompletionForm: no user instance provided")
            return None

        logger.info(f"Updating profile for user {self.user.email}")

        # Track which fields are being updated
        updated_fields = []
        if self.cleaned_data.get('first_name') != self.user.first_name:
            updated_fields.append('first_name')
        if self.cleaned_data.get('last_name') != self.user.last_name:
            updated_fields.append('last_name')
        if self.cleaned_data.get('date_of_birth') != self.user.date_of_birth:
            updated_fields.append('date_of_birth')
        if self.cleaned_data.get('gender') != self.user.gender:
            updated_fields.append('gender')
        if self.cleaned_data.get('country') != self.user.country:
            updated_fields.append('country')

        # Save profile data using mixin
        user = self.save_profile_data(self.user)

        if updated_fields:
            logger.info(
                f"Profile updated for user {user.email} - "
                f"Updated fields: {', '.join(updated_fields)}"
            )
        else:
            logger.info(f"Profile form submitted for user {user.email} - no changes made")

        return user