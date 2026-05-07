"""
Django forms for MysteryRun application.

This module contains form classes for handling user interactions in the mystery
running event application, including event registration, manual result submission,
and result verification by administrators.

Key Features:
- Event registration with distance selection and preference configuration
- Manual result submission with comprehensive file validation
- Administrative result verification with detailed audit trails
- Enhanced logging for user activity monitoring and security
- Comprehensive validation for data integrity and user safety

Form Security:
- File upload validation with MIME type checking
- Image integrity verification using PIL
- Size and dimension limits for uploaded files
- Input sanitization and validation for all fields
"""

# apps/runs/forms.py
import logging
import magic
from django import forms
from .models import EventRegistration, Distance, Event, UserActivity, EventResult

from django.core.exceptions import ValidationError
from django.utils import timezone
from decimal import Decimal
from PIL import Image, ImageFile

# Configure logger for runs form operations
logger = logging.getLogger(__name__)


class EventRegistrationForm(forms.ModelForm):
    """Form for users to register for mystery running events.

    This form handles user registration for mystery running events, allowing users
    to select their preferred distance, agree to terms, configure notifications,
    and set visibility preferences.

    Attributes:
        terms_accepted (BooleanField): Required checkbox for terms and conditions agreement.
        notifications_enabled (BooleanField): Optional setting for email notifications.
        public_participation (BooleanField): Whether to show user in public participants list.
        notes (CharField): Optional field for additional user notes.

    Meta:
        model: EventRegistration
        fields: Core registration fields including distance selection and preferences.

    Validation:
        - Terms acceptance is mandatory for registration
        - Distance must be available for the specific event
        - Notes field has reasonable length limits
        - All boolean preferences default to user-friendly values

    Logging:
        - Form initialization with event context
        - Validation success and failure events
        - User preference selections for analytics
        - Terms acceptance tracking for compliance
    """

    terms_accepted = forms.BooleanField(
        required=True,
        label="I agree to the event terms and conditions"
    )

    notifications_enabled = forms.BooleanField(
        required=False,
        initial=True,
        label="Receive email notifications about this event"
    )

    public_participation = forms.BooleanField(
        required=False,
        initial=True,
        label="Show my name in the participants list"
    )

    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
        label="Additional Notes (Optional)"
    )

    def __init__(self, *args, event=None, user=None, **kwargs):
        """Initialize the event registration form with context.

        Args:
            event (Event, optional): The event being registered for.
            user (CustomUser, optional): The user registering for the event.
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            - Stores event and user references for validation
            - Logs form initialization for analytics
            - May filter available distances based on event
        """
        self.event = event
        self.user = user
        super().__init__(*args, **kwargs)

        # Log form initialization
        if event and user:
            logger.info(
                f"EventRegistrationForm initialized for user {user.email} "
                f"registering for event {event.name}"
            )
        else:
            logger.debug("EventRegistrationForm initialized without context")

        # Filter distances to only those available for this event
        if event:
            self.fields['distance'].queryset = event.distances_available.all()
            logger.debug(
                f"Filtered distances for event {event.name}: "
                f"{list(event.distances_available.values_list('name', flat=True))}"
            )

    def clean_terms_accepted(self):
        """Validate that terms and conditions have been accepted.

        Returns:
            bool: True if terms are accepted.

        Raises:
            ValidationError: If terms are not accepted.

        Logging:
            Logs terms acceptance for compliance tracking.
        """
        terms_accepted = self.cleaned_data.get('terms_accepted')

        if not terms_accepted:
            logger.warning(
                f"Terms not accepted in registration form - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Event: {getattr(self.event, 'name', 'unknown')}"
            )
            raise ValidationError("You must accept the terms and conditions to register.")

        logger.info(
            f"Terms accepted for registration - "
            f"User: {getattr(self.user, 'email', 'unknown')}, "
            f"Event: {getattr(self.event, 'name', 'unknown')}"
        )

        return terms_accepted

    def clean_distance(self):
        """Validate that selected distance is available for the event.

        Returns:
            Distance: The validated distance selection.

        Raises:
            ValidationError: If distance is not available for this event.

        Logging:
            Logs distance selection for event analytics.
        """
        distance = self.cleaned_data.get('distance')

        if self.event and distance:
            if distance not in self.event.distances_available.all():
                logger.warning(
                    f"Invalid distance selection - User: {getattr(self.user, 'email', 'unknown')}, "
                    f"Event: {self.event.name}, Selected: {distance.name}, "
                    f"Available: {list(self.event.distances_available.values_list('name', flat=True))}"
                )
                raise ValidationError("Selected distance is not available for this event.")

            logger.info(
                f"Distance selected for registration - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Event: {self.event.name}, Distance: {distance.name}"
            )

        return distance

    def clean_notes(self):
        """Validate and sanitize user notes.

        Returns:
            str: Cleaned and validated notes.

        Raises:
            ValidationError: If notes exceed length limits or contain invalid content.

        Logging:
            Logs when users provide notes for engagement analytics.
        """
        notes = self.cleaned_data.get('notes', '').strip()

        # Length validation
        if len(notes) > 1000:
            logger.warning(
                f"Notes too long in registration - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Length: {len(notes)}"
            )
            raise ValidationError("Notes cannot exceed 1000 characters.")

        # Log when users provide notes
        if notes:
            logger.debug(
                f"Registration notes provided - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Event: {getattr(self.event, 'name', 'unknown')}, "
                f"Notes length: {len(notes)}"
            )

        return notes

    def clean(self):
        """Perform cross-field validation and log user preferences.

        Returns:
            dict: Cleaned form data.

        Side Effects:
            Logs user preference selections for analytics and engagement tracking.
        """
        cleaned_data = super().clean()

        # Log user preference analytics
        notifications = cleaned_data.get('notifications_enabled', True)
        public_participation = cleaned_data.get('public_participation', True)

        logger.info(
            f"Registration preferences selected - "
            f"User: {getattr(self.user, 'email', 'unknown')}, "
            f"Event: {getattr(self.event, 'name', 'unknown')}, "
            f"Notifications: {notifications}, Public: {public_participation}"
        )

        return cleaned_data

    class Meta:
        model = EventRegistration
        fields = ['distance', 'notes', 'public_participation', 'receive_notifications']
        widgets = {
            'distance': forms.Select(attrs={'class': 'form-select'}),
        }


class ManualResultForm(forms.Form):
    """Form for users to manually submit their running activity results.

    This form allows users to submit their mystery run results manually by providing
    start time, distance, completion time, and uploading a screenshot as proof.
    Includes comprehensive validation for security and data integrity.

    Attributes:
        start_time (DateTimeField): When the user started their run.
        distance_km (DecimalField): Distance covered in kilometers.
        time_input (CharField): Completion time in HH:MM:SS or MM:SS format.
        screenshot (ImageField): Required screenshot proof from running app.
        notes (CharField): Optional additional notes about the run.

    Constants:
        MAX_FILE_SIZE (int): Maximum allowed file size (5MB).
        MIN_FILE_SIZE (int): Minimum required file size (1KB).
        MAX_IMAGE_WIDTH/HEIGHT (int): Maximum image dimensions (4000px).
        MIN_IMAGE_WIDTH/HEIGHT (int): Minimum image dimensions (100px).
        ALLOWED_EXTENSIONS (list): Permitted file extensions.
        ALLOWED_MIME_TYPES (list): Permitted MIME types for security.

    Security Features:
        - File type validation using python-magic
        - Image integrity verification with PIL
        - Size and dimension validation
        - MIME type verification for security
        - Input sanitization for all fields

    Logging:
        - Form initialization and submission attempts
        - File upload validation events
        - Security validation failures
        - Performance data for analytics
    """

    start_time = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        label="Start time",
        help_text="Exact time when you started to run",
        required=True
    )

    distance_km = forms.DecimalField(
        max_digits=7,
        decimal_places=2,
        min_value=Decimal('0.01'),
        label="Distance (km)",
        help_text="Distance that you've run",
        required=True
    )

    time_input = forms.CharField(
        max_length=20,
        label="Time",
        help_text="Format: HH:MM:SS or MM:SS (for example: 1:23:45 or 23:45)",
        required=True
    )

    # File size limits
    MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB
    MIN_FILE_SIZE = 1024  # 1KB minimum

    # Image dimension limits
    MAX_IMAGE_WIDTH = 4000
    MAX_IMAGE_HEIGHT = 4000
    MIN_IMAGE_WIDTH = 100
    MIN_IMAGE_HEIGHT = 100

    # Allowed file extensions (restrictive list)
    ALLOWED_EXTENSIONS = ['.jpg', '.jpeg', '.png']  # Removed .webp for max compatibility

    # Allowed MIME types (verified with python-magic)
    ALLOWED_MIME_TYPES = [
        'image/jpeg',
        'image/png'
    ]

    screenshot = forms.ImageField(
        label="Result screenshot",
        help_text="Upload screenshot from your running app (Garmin, Strava, Runconnect, etc.)",
        required=True
    )

    notes = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 3}),
        required=False,
        label="Notes",
        help_text="Any note you would like to add"
    )

    def __init__(self, *args, event_registration=None, user=None, **kwargs):
        """Initialize the manual result submission form with context.

        Args:
            event_registration (EventRegistration, optional): The registration this
                result submission is associated with, used for validation.
            user (CustomUser, optional): The user submitting the result.
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            Logs form initialization for result submission tracking.
        """
        self.event_registration = event_registration
        self.user = user
        super().__init__(*args, **kwargs)

        # Log form initialization
        if event_registration and user:
            logger.info(
                f"ManualResultForm initialized for user {user.email} "
                f"submitting result for event {event_registration.event.name}"
            )
        else:
            logger.debug("ManualResultForm initialized without full context")

    def clean_screenshot(self):
        """Validate uploaded screenshot for security and format compliance.

        Performs comprehensive validation including:
        - File size limits
        - MIME type verification using python-magic
        - Image integrity and dimension checks using PIL
        - Security validation to prevent malicious uploads

        Returns:
            ImageField: The validated screenshot file.

        Raises:
            ValidationError: If the file fails any validation checks.

        Logging:
            - File upload attempts and validation results
            - Security validation failures
            - File characteristics for analytics
        """
        screenshot = self.cleaned_data.get('screenshot')

        if not screenshot:
            logger.warning(
                f"Screenshot required but not provided - "
                f"User: {getattr(self.user, 'email', 'unknown')}"
            )
            raise ValidationError("Screenshot is required")

        logger.info(
            f"Validating screenshot upload - "
            f"User: {getattr(self.user, 'email', 'unknown')}, "
            f"File size: {screenshot.size} bytes, "
            f"Content type: {screenshot.content_type}"
        )

        # 1. Check file size
        if screenshot.size > self.MAX_FILE_SIZE:
            logger.warning(
                f"Screenshot file too large - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Size: {screenshot.size} bytes, Max: {self.MAX_FILE_SIZE}"
            )
            raise ValidationError(
                f"File too large. Maximum: {self.MAX_FILE_SIZE // (1024 * 1024)}MB"
            )

        if screenshot.size < self.MIN_FILE_SIZE:
            logger.warning(
                f"Screenshot file too small - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Size: {screenshot.size} bytes"
            )
            raise ValidationError("File too small. Minimum: 1KB")

        # 2. Verify MIME type with python-magic (more reliable than content_type)
        try:
            file_content = screenshot.read()
            screenshot.seek(0)  # Reset file pointer

            detected_mime = magic.from_buffer(file_content, mime=True)

            logger.debug(
                f"MIME type detection - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Detected: {detected_mime}, "
                f"Content-Type header: {screenshot.content_type}"
            )

            if detected_mime not in self.ALLOWED_MIME_TYPES:
                logger.warning(
                    f"Invalid file format detected - "
                    f"User: {getattr(self.user, 'email', 'unknown')}, "
                    f"MIME type: {detected_mime}"
                )
                raise ValidationError(
                    f"Invalid file format detected: {detected_mime}. "
                    f"Only JPG and PNG images are allowed."
                )
        except Exception as e:
            logger.error(
                f"File type verification failed - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Error: {str(e)}"
            )
            raise ValidationError("Could not verify file type. Please try again.")

        # 3. Validate image with PIL (dimensions + integrity)
        try:
            Image.MAX_IMAGE_PIXELS = self.MAX_IMAGE_WIDTH * self.MAX_IMAGE_HEIGHT
            ImageFile.LOAD_TRUNCATED_IMAGES = False

            screenshot.seek(0)
            with Image.open(screenshot) as img:
                img.verify()  # Check image integrity

                width, height = img.size

                logger.debug(
                    f"Image validation - "
                    f"User: {getattr(self.user, 'email', 'unknown')}, "
                    f"Dimensions: {width}x{height}"
                )

                if width > self.MAX_IMAGE_WIDTH or height > self.MAX_IMAGE_HEIGHT:
                    logger.warning(
                        f"Image dimensions too large - "
                        f"User: {getattr(self.user, 'email', 'unknown')}, "
                        f"Size: {width}x{height}, Max: {self.MAX_IMAGE_WIDTH}x{self.MAX_IMAGE_HEIGHT}"
                    )
                    raise ValidationError(f"Image too large. Max: {self.MAX_IMAGE_WIDTH}x{self.MAX_IMAGE_HEIGHT}px")

                if width < self.MIN_IMAGE_WIDTH or height < self.MIN_IMAGE_HEIGHT:
                    logger.warning(
                        f"Image dimensions too small - "
                        f"User: {getattr(self.user, 'email', 'unknown')}, "
                        f"Size: {width}x{height}, Min: {self.MIN_IMAGE_WIDTH}x{self.MIN_IMAGE_HEIGHT}"
                    )
                    raise ValidationError(f"Image too small. Min: {self.MIN_IMAGE_WIDTH}x{self.MIN_IMAGE_HEIGHT}px")

                logger.info(
                    f"Screenshot validation successful - "
                    f"User: {getattr(self.user, 'email', 'unknown')}, "
                    f"Size: {screenshot.size} bytes, Dimensions: {width}x{height}"
                )

                return screenshot

        except ValidationError:
            raise
        except Exception as e:
            logger.error(
                f"Image validation failed - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Error: {str(e)}"
            )
            raise ValidationError("Invalid or corrupted image file")
        finally:
            screenshot.seek(0)

    def clean_time_input(self):
        """Parse and validate the time input string.

        Accepts time in two formats:
        - HH:MM:SS (hours:minutes:seconds)
        - MM:SS (minutes:seconds)

        Returns:
            int: Total time in seconds.

        Raises:
            ValidationError: If the time format is invalid or time is <= 0.

        Logging:
            Logs time input validation for performance analytics.
        """
        time_str = self.cleaned_data['time_input'].strip()

        logger.debug(
            f"Validating time input - "
            f"User: {getattr(self.user, 'email', 'unknown')}, "
            f"Input: '{time_str}'"
        )

        try:
            if ':' in time_str:
                parts = time_str.split(':')
                if len(parts) == 2:  # MM:SS
                    minutes, seconds = map(int, parts)
                    total_seconds = minutes * 60 + seconds
                elif len(parts) == 3:  # HH:MM:SS
                    hours, minutes, seconds = map(int, parts)
                    total_seconds = hours * 3600 + minutes * 60 + seconds
                else:
                    raise ValueError("Wrong format")
            else:
                total_seconds = int(time_str)

            if total_seconds <= 0:
                logger.warning(
                    f"Invalid time value - "
                    f"User: {getattr(self.user, 'email', 'unknown')}, "
                    f"Seconds: {total_seconds}"
                )
                raise ValidationError("Time should be > 0")

            logger.info(
                f"Time input validated - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Input: '{time_str}', Seconds: {total_seconds}"
            )

            return total_seconds

        except (ValueError, TypeError) as e:
            logger.warning(
                f"Time format validation failed - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Input: '{time_str}', Error: {str(e)}"
            )
            raise ValidationError("Wrong format. Use HH:MM:SS or MM:SS")

    def clean_distance_km(self):
        """Validate distance input.

        Returns:
            Decimal: Validated distance in kilometers.

        Raises:
            ValidationError: If distance is unrealistic or invalid.

        Logging:
            Logs distance validation for performance analytics.
        """
        distance = self.cleaned_data.get('distance_km')

        if distance:
            # Reasonable distance limits for running events
            if distance > 500:  # 500km seems like a reasonable maximum
                logger.warning(
                    f"Unrealistic distance submitted - "
                    f"User: {getattr(self.user, 'email', 'unknown')}, "
                    f"Distance: {distance}km"
                )
                raise ValidationError("Distance seems unrealistic. Please check your input.")

            logger.debug(
                f"Distance validated - "
                f"User: {getattr(self.user, 'email', 'unknown')}, "
                f"Distance: {distance}km"
            )

        return distance

    def clean(self):
        """Perform cross-field validation and calculate derived values.

        Calculates the end time based on start time and duration, and performs
        any additional validation that requires multiple field values.

        Returns:
            dict: The cleaned data with calculated end_time added.

        Logging:
            Logs successful form validation and calculated metrics.
        """
        cleaned_data = super().clean()
        start_time = cleaned_data.get('start_time')
        time_seconds = cleaned_data.get('time_input')
        distance = cleaned_data.get('distance_km')

        if start_time and time_seconds:
            end_time = start_time + timezone.timedelta(seconds=time_seconds)
            cleaned_data['end_time'] = end_time

            # Calculate pace for logging
            if distance and distance > 0:
                pace_seconds = time_seconds / float(distance)
                pace_minutes = pace_seconds / 60

                logger.info(
                    f"Manual result form validation successful - "
                    f"User: {getattr(self.user, 'email', 'unknown')}, "
                    f"Distance: {distance}km, Duration: {time_seconds}s, "
                    f"Pace: {pace_minutes:.2f} min/km, "
                    f"Start: {start_time}, End: {end_time}"
                )

        return cleaned_data


class VerificationForm(forms.ModelForm):
    """Form for administrators to verify submitted event results.

    This form allows administrators to review and verify user-submitted results,
    updating the verification status and adding verification notes for record-keeping.

    Meta:
        model: EventResult
        fields: verification_status and verification_notes for admin review process.

    Security Features:
        - Only accessible to users with moderator permissions
        - Comprehensive audit trail through verification notes
        - Status change logging for accountability

    Logging:
        - Form initialization with result context
        - Verification status changes with moderator information
        - Notes addition for audit trail
    """

    def __init__(self, *args, result=None, moderator=None, **kwargs):
        """Initialize the verification form with context.

        Args:
            result (EventResult, optional): The result being verified.
            moderator (CustomUser, optional): The moderator performing verification.
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Side Effects:
            Logs form initialization for verification tracking.
        """
        self.result = result
        self.moderator = moderator
        super().__init__(*args, **kwargs)

        # Log verification form initialization
        if result and moderator:
            logger.info(
                f"VerificationForm initialized - "
                f"Moderator: {moderator.email}, "
                f"Result: {result.registration.user.email} in {result.registration.event.name}, "
                f"Current status: {result.verification_status}"
            )
        else:
            logger.debug("VerificationForm initialized without full context")

    def clean_verification_notes(self):
        """Validate verification notes.

        Returns:
            str: Cleaned verification notes.

        Raises:
            ValidationError: If notes are too long or contain invalid content.

        Logging:
            Logs when verification notes are provided.
        """
        notes = self.cleaned_data.get('verification_notes', '').strip()

        if len(notes) > 2000:
            logger.warning(
                f"Verification notes too long - "
                f"Moderator: {getattr(self.moderator, 'email', 'unknown')}, "
                f"Length: {len(notes)}"
            )
            raise ValidationError("Verification notes cannot exceed 2000 characters.")

        if notes:
            logger.debug(
                f"Verification notes provided - "
                f"Moderator: {getattr(self.moderator, 'email', 'unknown')}, "
                f"Notes length: {len(notes)}"
            )

        return notes

    def clean(self):
        """Perform verification form validation and logging.

        Returns:
            dict: Cleaned form data.

        Side Effects:
            Logs verification decisions for audit trail.
        """
        cleaned_data = super().clean()
        verification_status = cleaned_data.get('verification_status')

        if verification_status and self.result:
            # Log verification decision
            if verification_status != self.result.verification_status:
                logger.info(
                    f"Verification status change - "
                    f"Moderator: {getattr(self.moderator, 'email', 'unknown')}, "
                    f"Result: {self.result.registration.user.email}, "
                    f"Event: {self.result.registration.event.name}, "
                    f"Status: {self.result.verification_status} → {verification_status}"
                )

        return cleaned_data

    class Meta:
        model = EventResult
        fields = ['verification_status', 'verification_notes']
        widgets = {
            'verification_status': forms.Select(
                attrs={'class': 'form-select mb-3'}
            ),
            'verification_notes': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 4,
                    'placeholder': 'Add notes about verification'
                }
            ),
        }