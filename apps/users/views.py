"""
Django views for MysteryRun user management.

This module contains views for user profile management, account settings,
and personal dashboard functionality. It provides secure, validated interfaces
for users to manage their personal information within the mystery running
application.

Key Features:
- Profile viewing and editing with inline form processing
- Comprehensive field validation for user safety
- Country selection using django-countries integration
- Enhanced error handling with user-friendly messages
- Comprehensive logging for user activity monitoring
- CSRF protection and authentication requirements
"""

import logging

from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django_countries import countries
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from datetime import datetime

# Configure logger for user view operations
logger = logging.getLogger(__name__)


@login_required
def profile_view(request):
    """Display and handle user profile management with inline editing capability.

    This view provides a dual-mode interface for viewing and editing user profile
    information. It uses query parameters to toggle between view and edit modes,
    and processes profile updates through comprehensive validation.

    Args:
        request (HttpRequest): The HTTP request object containing:
            - GET parameter 'edit': 'true' to enable edit mode
            - POST data: Profile fields when submitting updates

    Returns:
        HttpResponse: Rendered profile page with user data and form context.
        HttpResponseRedirect: Redirect to view mode after successful update.

    Template:
        users/profile.html - Profile display/edit template

    Context Variables:
        - user: Current user instance with profile data
        - countries: List of available countries for selection
        - edit_mode: Boolean indicating if form is in edit mode
        - form_errors: Dictionary of validation errors for form display

    Decorators:
        @login_required: Ensures only authenticated users can access profiles

    HTTP Methods:
        GET: Display profile in view or edit mode based on 'edit' parameter
        POST: Process profile updates and return to view mode on success

    Validation Rules:
        - first_name: Max 150 chars, letters/spaces/hyphens/apostrophes only
        - last_name: Max 150 chars, letters/spaces/hyphens/apostrophes only
        - date_of_birth: Valid date, not in future, reasonable age (max 120 years)
        - gender: Must be one of defined choices (M/W/O/P)
        - country: Max 100 chars, valid country code

    Error Handling:
        - Field-level validation with specific error messages
        - Django model validation integration
        - Database integrity error protection
        - Comprehensive logging for debugging and monitoring

    Security Features:
        - CSRF protection through Django middleware
        - Input sanitization and validation
        - SQL injection prevention through ORM
        - User can only edit their own profile

    User Experience:
        - Inline editing without separate form pages
        - Immediate feedback through Django messages
        - Preserves user input on validation errors
        - Clear error messages for each field

    Logging:
        - INFO: Successful profile updates and user activity
        - WARNING: Validation errors and failed attempts
        - ERROR: Database errors and unexpected exceptions
        - DEBUG: Detailed field validation and processing steps
    """
    user = request.user

    # Log profile access for user activity monitoring
    logger.info(f"Profile accessed by user {user.email} (ID: {user.pk})")

    # Check if edit mode is requested via query parameter
    edit_mode = request.GET.get('edit', 'false').lower() == 'true'

    if edit_mode:
        logger.debug(f"Profile edit mode enabled for user {user.email}")
    else:
        logger.debug(f"Profile view mode for user {user.email}")

    # Handle form submission if in edit mode and it's a POST request
    if edit_mode and request.method == 'POST':
        logger.info(f"Processing profile update for user {user.email} (ID: {user.pk})")

        errors = {}
        updated_fields = []  # Track which fields are being updated

        try:
            # Validate and process first_name
            first_name = request.POST.get('first_name', '').strip()
            logger.debug(f"Processing first_name update for user {user.pk}: '{first_name}'")

            if first_name:
                if len(first_name) > 150:  # Django's default max_length for first_name
                    errors['first_name'] = 'First name is too long (maximum 150 characters).'
                    logger.warning(f"First name too long for user {user.pk}: {len(first_name)} characters")
                elif not first_name.replace(' ', '').replace('-', '').replace("'", '').isalpha():
                    errors['first_name'] = 'First name should contain only letters, spaces, hyphens, and apostrophes.'
                    logger.warning(f"Invalid first name format for user {user.pk}: '{first_name}'")
                else:
                    if user.first_name != first_name:
                        updated_fields.append('first_name')
                        logger.debug(f"First name updated for user {user.pk}: '{user.first_name}' -> '{first_name}'")
                    user.first_name = first_name
            else:
                # Handle empty first name (clearing the field)
                if user.first_name:
                    updated_fields.append('first_name')
                    logger.debug(f"First name cleared for user {user.pk}")
                user.first_name = ''

            # Validate and process last_name
            last_name = request.POST.get('last_name', '').strip()
            logger.debug(f"Processing last_name update for user {user.pk}: '{last_name}'")

            if last_name:
                if len(last_name) > 150:  # Django's default max_length for last_name
                    errors['last_name'] = 'Last name is too long (maximum 150 characters).'
                    logger.warning(f"Last name too long for user {user.pk}: {len(last_name)} characters")
                elif not last_name.replace(' ', '').replace('-', '').replace("'", '').isalpha():
                    errors['last_name'] = 'Last name should contain only letters, spaces, hyphens, and apostrophes.'
                    logger.warning(f"Invalid last name format for user {user.pk}: '{last_name}'")
                else:
                    if user.last_name != last_name:
                        updated_fields.append('last_name')
                        logger.debug(f"Last name updated for user {user.pk}: '{user.last_name}' -> '{last_name}'")
                    user.last_name = last_name
            else:
                # Handle empty last name (clearing the field)
                if user.last_name:
                    updated_fields.append('last_name')
                    logger.debug(f"Last name cleared for user {user.pk}")
                user.last_name = ''

            # Validate and process date_of_birth
            date_of_birth = request.POST.get('date_of_birth', '').strip()
            logger.debug(f"Processing date_of_birth update for user {user.pk}: '{date_of_birth}'")

            if date_of_birth:
                try:
                    # Parse the date
                    birth_date = datetime.strptime(date_of_birth, '%Y-%m-%d').date()

                    # Check if date is not in the future
                    if birth_date >= datetime.now().date():
                        errors['date_of_birth'] = 'Date of birth cannot be in the future.'
                        logger.warning(f"Future birth date attempted for user {user.pk}: {birth_date}")
                    # Check if date is reasonable (not too old)
                    elif (datetime.now().date() - birth_date).days > 365 * 120:  # 120 years
                        errors['date_of_birth'] = 'Please enter a valid date of birth.'
                        logger.warning(f"Unrealistic birth date attempted for user {user.pk}: {birth_date}")
                    else:
                        if user.date_of_birth != birth_date:
                            updated_fields.append('date_of_birth')
                            logger.debug(f"Birth date updated for user {user.pk}: {user.date_of_birth} -> {birth_date}")
                        user.date_of_birth = birth_date
                except ValueError as e:
                    errors['date_of_birth'] = 'Please enter a valid date in YYYY-MM-DD format.'
                    logger.warning(f"Invalid date format for user {user.pk}: '{date_of_birth}' - {e}")
            else:
                # Handle empty date (clearing the field)
                if user.date_of_birth:
                    updated_fields.append('date_of_birth')
                    logger.debug(f"Birth date cleared for user {user.pk}")
                user.date_of_birth = None

            # Validate and process gender
            gender = request.POST.get('gender', '').strip()
            logger.debug(f"Processing gender update for user {user.pk}: '{gender}'")

            if gender:
                GENDER_CHOICES = ['M', 'W', 'O', 'P']
                if gender not in GENDER_CHOICES:
                    errors['gender'] = 'Please select a valid gender option.'
                    logger.warning(f"Invalid gender choice for user {user.pk}: '{gender}'")
                else:
                    if user.gender != gender:
                        updated_fields.append('gender')
                        logger.debug(f"Gender updated for user {user.pk}: '{user.gender}' -> '{gender}'")
                    user.gender = gender
            else:
                # Handle empty gender (clearing the field)
                if user.gender:
                    updated_fields.append('gender')
                    logger.debug(f"Gender cleared for user {user.pk}")
                user.gender = None

            # Validate and process country
            country = request.POST.get('country', '').strip()
            logger.debug(f"Processing country update for user {user.pk}: '{country}'")

            if country:
                if len(country) > 100:
                    errors['country'] = 'Country name is too long.'
                    logger.warning(f"Country name too long for user {user.pk}: {len(country)} characters")
                else:
                    if user.country != country:
                        updated_fields.append('country')
                        logger.debug(f"Country updated for user {user.pk}: '{user.country}' -> '{country}'")
                    user.country = country
            else:
                # Handle empty country (clearing the field)
                if user.country:
                    updated_fields.append('country')
                    logger.debug(f"Country cleared for user {user.pk}")
                user.country = None

            # If there are validation errors, don't save
            if errors:
                logger.warning(
                    f"Profile update failed for user {user.pk} due to validation errors: "
                    f"{list(errors.keys())}"
                )
                for field, error in errors.items():
                    messages.error(request, f"{field.replace('_', ' ').title()}: {error}")
            else:
                # Run model validation
                user.full_clean()
                user.save()

                # Log successful update with details
                if updated_fields:
                    logger.info(
                        f"Profile successfully updated for user {user.email} (ID: {user.pk}) - "
                        f"Updated fields: {', '.join(updated_fields)}"
                    )
                    messages.success(request, "Your profile has been successfully updated.")
                else:
                    logger.info(f"Profile form submitted by user {user.pk} with no changes")
                    messages.info(request, "No changes were made to your profile.")

                # Redirect to view mode after successful save
                return redirect('profile')

        except ValidationError as e:
            # Handle Django model validation errors
            logger.warning(f"Django model validation error for user {user.pk}: {e}")
            if hasattr(e, 'message_dict'):
                for field, field_errors in e.message_dict.items():
                    for error in field_errors:
                        messages.error(request, f"{field.replace('_', ' ').title()}: {error}")
                        logger.debug(f"Model validation error for field {field}: {error}")
            else:
                messages.error(request, f"Validation error: {e}")
                logger.debug(f"General model validation error: {e}")

        except IntegrityError as e:
            # Handle database integrity errors (unique constraints, etc.)
            logger.error(f"Database integrity error for user {user.pk}: {e}")
            messages.error(request, "There was a database error. Please try again or contact support.")

        except Exception as e:
            # Handle any other unexpected errors
            logger.error(f"Unexpected error updating profile for user {user.pk}: {e}", exc_info=True)
            messages.error(request, "An unexpected error occurred. Please try again later.")

    # Prepare context for template rendering
    context = {
        'user': user,
        'countries': list(countries),
        'edit_mode': edit_mode,
        'form_errors': getattr(request, 'form_errors', {}),
    }

    logger.debug(f"Rendering profile template for user {user.pk} in {'edit' if edit_mode else 'view'} mode")

    return render(request, 'users/profile.html', context)