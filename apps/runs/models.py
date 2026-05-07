import os
import uuid
import logging
from datetime import timedelta
from decimal import Decimal

from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError

from apps.users.models import CustomUser, StravaAccount

# Get logger for this module
logger = logging.getLogger('apps.runs.models')


class Distance(models.Model):
    """Model representing available distances for running events.

    This model defines the different distance options that can be made available
    for mystery running events (e.g., 5K, 10K, Half Marathon, Marathon).

    Attributes:
        name (str): Human-readable name of the distance (e.g., "5K", "10K", "Half Marathon").
            Max length: 50 characters.
        distance_km (Decimal): The actual distance in kilometers with precision up to 3 decimal places.
            Max digits: 5, decimal places: 3. Example: 42.195 for marathon.

    Meta:
        ordering: Orders distances by distance_km in ascending order.

    Example:
        >>> distance = Distance.objects.create(name="5K", distance_km=5.000)
        >>> str(distance)
        '5.0'
    """
    name = models.CharField(
        max_length=50,
        help_text="Human-readable name of the distance (e.g., '5K', '10K', 'Half Marathon')"
    )
    distance_km = models.DecimalField(
        max_digits=5,
        decimal_places=3,
        help_text="Distance in kilometers (e.g., 5.000, 21.097, 42.195)"
    )

    class Meta:
        ordering = ['distance_km']
        verbose_name = "Distance"
        verbose_name_plural = "Distances"

    def __str__(self):
        """Return string representation of the distance.

        Returns:
            str: The distance value as a float string.
        """
        return str(float(self.distance_km))

    def save(self, *args, **kwargs):
        """Save the distance instance with logging.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Logs:
            Info level when a new distance is created or existing one is updated.
        """
        is_new = self.pk is None
        super().save(*args, **kwargs)

        if is_new:
            logger.info(f"New distance created: {self.name} ({self.distance_km}km)")
        else:
            logger.info(f"Distance updated: {self.name} ({self.distance_km}km)")

    def clean(self):
        """Validate the distance model fields.

        Raises:
            ValidationError: If distance_km is not positive.
        """
        if self.distance_km <= 0:
            raise ValidationError("Distance must be greater than 0")

class Event(models.Model):
    """Model representing a mystery running event with unknown start time.

    This model defines running events that have a time window during which they might
    start unexpectedly. Users register for the event but don't know exactly when it
    will begin - only that it will start sometime within the specified window.
    Once triggered, participants have a limited time (default 24 hours) to complete their run.

    Attributes:
        name (str): Name of the event. Max length: 200 characters.
        description (str): Detailed description of the event. Optional.
        distances_available (ManyToManyField): Available distance options for this event.
        start_window (datetime): Beginning of the potential event start window.
        end_window (datetime): End of the potential event start window.
        trigger_time (datetime): Actual time when the event was triggered (null until triggered).
        event_running_window (int): Duration in days that participants have to complete the event.
            Default: 1 day.
        created_at (datetime): Timestamp when the event was created.
        updated_at (datetime): Timestamp when the event was last updated.
        is_registration_open (bool): Whether registration is currently open. Default: False.
        result_submission_window (int): Additional days after event ends to submit results.
            Default: 5 days.
        allow_result_edits (bool): Whether participants can edit their results. Default: True.
        allow_result_edits_after_end (bool): Whether edits are allowed after event ends.
            Default: False.
        entry_fee (int): Cost to participate in the event in cents. Default: 0 (free).
        is_cancelled (bool): Whether the event has been cancelled. Default: False.

    Properties:
        is_upcoming: True if the event hasn't started its window yet.
        is_waiting: True if the event is within its window but not yet triggered.
        is_running: True if the event is currently active (triggered and within completion window).
        is_finished: True if the event completion window has ended.
        is_open_for_result_submission: True if results can still be submitted.
        status: Current status string of the event.
        get_event_running_window_end: Calculated end time of the event running window.

    Example:
        >>> from django.utils import timezone
        >>> from datetime import timedelta
        >>>
        >>> event = Event.objects.create(
        ...     name="Mystery Marathon",
        ...     start_window=timezone.now() + timedelta(days=7),
        ...     end_window=timezone.now() + timedelta(days=14),
        ...     event_running_window=2
        ... )
        >>> event.status
        'upcoming'
    """
    name = models.CharField(
        max_length=200,
        help_text="Name of the mystery running event"
    )
    description = models.TextField(
        blank=True,
        help_text="Detailed description of the event rules and format"
    )
    distances_available = models.ManyToManyField(
        Distance,
        related_name='events',
        help_text="Available distances for this event"
    )

    # Event timing
    start_window = models.DateTimeField(
        help_text="Start of the potential event trigger window"
    )
    end_window = models.DateTimeField(
        help_text="End of the potential event trigger window"
    )
    trigger_time = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Actual time when the event was triggered"
    )

    first_notification_sent = models.BooleanField(default=False)
    second_notification_sent = models.BooleanField(default=False)

    event_running_window = models.IntegerField(
        default=1,
        help_text="Duration in days that participants have to complete the event"
    )

    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Event control
    is_registration_open = models.BooleanField(
        default=False,
        help_text="Whether new registrations are accepted"
    )
    result_submission_window = models.IntegerField(
        default=5,
        help_text="Additional days after event ends to submit results"
    )
    allow_result_edits = models.BooleanField(
        default=True,
        help_text="Whether participants can edit their submitted results"
    )
    allow_result_edits_after_end = models.BooleanField(
        default=False,
        help_text="Whether result edits are allowed after the event ends"
    )

    # Payment
    entry_fee = models.IntegerField(
        default=0,
        help_text="Entry fee in cents (0 = free event)"
    )

    # Event status
    is_cancelled = models.BooleanField(
        default=False,
        help_text="Whether the event has been cancelled"
    )

    class Meta:
        ordering = ['-start_window']
        verbose_name = "Event"
        verbose_name_plural = "Events"

    def __str__(self):
        """Return string representation of the event.

        Returns:
            str: The event name.
        """
        return self.name

    def save(self, *args, **kwargs):
        """Save the event instance with logging.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Logs:
            Info level when a new event is created or existing one is updated.
            Warning level when an event is cancelled.
        """
        is_new = self.pk is None
        old_cancelled_status = None
        old_trigger_time = None

        if not is_new:
            old_instance = Event.objects.get(pk=self.pk)
            old_cancelled_status = old_instance.is_cancelled
            old_trigger_time = old_instance.trigger_time

        super().save(*args, **kwargs)

        if is_new:
            logger.info(f"New event created: '{self.name}' "
                        f"(window: {self.start_window} - {self.end_window})")
        else:
            # Log status changes
            if old_cancelled_status != self.is_cancelled and self.is_cancelled:
                logger.warning(f"Event cancelled: '{self.name}'")
            elif old_trigger_time != self.trigger_time and self.trigger_time:
                logger.info(f"Event triggered: '{self.name}' at {self.trigger_time}")
            else:
                logger.info(f"Event updated: '{self.name}'")

    def clean(self):
        """Validate the event model fields.

        Raises:
            ValidationError: If validation fails for any field.
        """
        errors = {}

        if self.start_window and self.end_window:
            if self.start_window >= self.end_window:
                errors['end_window'] = "End window must be after start window"

        if self.event_running_window <= 0:
            errors['event_running_window'] = "Event running window must be positive"

        if self.result_submission_window < 0:
            errors['result_submission_window'] = "Result submission window cannot be negative"

        if self.entry_fee < 0:
            errors['entry_fee'] = "Entry fee cannot be negative"

        if errors:
            raise ValidationError(errors)

    def trigger_event(self):
        """Trigger the event to start.

        This method sets the trigger_time to the current time, marking the
        beginning of the event running window.

        Returns:
            bool: True if event was successfully triggered, False otherwise.

        Raises:
            ValidationError: If the event cannot be triggered (already triggered,
                cancelled, or not in waiting state).

        Logs:
            Info level when event is successfully triggered.
            Warning level when trigger attempt fails.
        """
        if self.is_cancelled:
            logger.warning(f"Cannot trigger cancelled event: '{self.name}'")
            raise ValidationError("Cannot trigger a cancelled event")

        if self.trigger_time is not None:
            logger.warning(f"Event '{self.name}' has already been triggered")
            raise ValidationError("Event has already been triggered")

        if not self.is_waiting:
            logger.warning(f"Event '{self.name}' is not in waiting state for triggering")
            raise ValidationError("Event is not in waiting state")

        self.trigger_time = timezone.now()
        self.save()

        logger.info(f"Event '{self.name}' successfully triggered at {self.trigger_time}")
        return True

    def get_registered_count(self):
        """Get the total number of registrations for this event.

        Returns:
            int: Number of users registered for this event.
        """
        count = self.registrations.count()
        logger.debug(f"Event '{self.name}' has {count} registrations")
        return count

    def get_total_distance_covered(self):
        """Calculate the total distance covered by all participants with results.

        Returns:
            float: Total distance in kilometers covered by all participants who have submitted results.
        """
        total = self.registrations.filter(
            event_result__isnull=False
        ).aggregate(
            total_distance=models.Sum('event_result__distance')
        )['total_distance'] or 0

        logger.debug(f"Event '{self.name}' total distance covered: {total}km")
        return total

    @property
    def get_event_running_window_end(self):
        """Calculate when the event running window ends.

        Returns:
            datetime: The end time of the event running window, or None if not triggered.
        """
        if self.trigger_time is None:
            return None
        return self.trigger_time + timedelta(days=self.event_running_window)

    @property
    def is_upcoming(self):
        """Check if the event is upcoming.

        An event is upcoming if the current time is before the start window
        and the event is not cancelled.

        Returns:
            bool: True if the event is upcoming, False otherwise.
        """
        if self.is_cancelled:
            return False
        now = timezone.now()
        return now < self.start_window

    @property
    def is_running(self):
        """Check if the event is currently running.

        An event is running if it has been triggered and the current time is within
        the event running window.

        Returns:
            bool: True if the event is currently running, False otherwise.
        """
        if self.is_cancelled or self.trigger_time is None:
            return False
        now = timezone.now()
        return self.trigger_time <= now <= self.trigger_time + timedelta(days=self.event_running_window)

    @property
    def is_finished(self):
        """Check if the event has finished.

        An event is finished if it was triggered and the current time is past
        the event running window.

        Returns:
            bool: True if the event is finished, False otherwise.
        """
        if self.is_cancelled or self.trigger_time is None:
            return False
        now = timezone.now()
        return now > self.trigger_time + timedelta(days=self.event_running_window)

    @property
    def is_waiting(self):
        """Check if the event is in waiting state.

        An event is waiting if it's within its potential start window but
        hasn't been triggered yet and is not cancelled.

        Returns:
            bool: True if the event is waiting to be triggered, False otherwise.
        """
        if self.is_cancelled or self.is_running:
            return False

        now = timezone.now()
        return self.start_window <= now <= self.end_window

    @property
    def is_open_for_result_submission(self):
        """Check if results can still be submitted for this event.

        Results can be submitted during the event running window plus the
        additional result submission window.

        Returns:
            bool: True if results can still be submitted, False otherwise.
        """
        if self.is_cancelled or self.trigger_time is None:
            return False
        now = timezone.now()
        submission_deadline = (self.trigger_time +
                               timedelta(days=self.event_running_window) +
                               timedelta(days=self.result_submission_window))
        return self.trigger_time <= now <= submission_deadline

    @property
    def status(self):
        """Get the current status of the event.

        Returns:
            str: Current status - one of: "finished", "cancelled", "upcoming",
                 "running", "waiting", or "n/a".
        """
        if self.is_finished:
            return "finished"
        elif self.is_cancelled:
            return "cancelled"
        elif self.is_upcoming:
            return "upcoming"
        elif self.is_running:
            return "running"
        elif self.is_waiting:
            return "waiting"
        return "n/a"

class EventRegistration(models.Model):
    """Model representing a user's registration for a specific event.

    This model tracks user registrations for mystery running events, including
    payment status, chosen distance, and registration metadata.

    Attributes:
        id (UUID): Unique identifier for the registration.
        user (ForeignKey): The user who registered.
        event (ForeignKey): The event being registered for.
        distance (ForeignKey): The chosen distance for this registration.
        status (str): Current registration status (pending_payment, confirmed, etc.).
        registration_date (datetime): When the registration was created.
        confirmation_date (datetime): When the registration was confirmed.
        notes (str): Additional notes from the user.
        public_participation (bool): Whether to show user in public participants list.
        receive_notifications (bool): Whether user wants to receive event notifications.
        registration_number (str): Unique registration/bib number.
        has_completed (bool): Whether the user has completed the event.

    Properties:
        has_result: True if the user has submitted a result for this registration.

    Example:
        >>> registration = EventRegistration.objects.create(
        ...     user=user,
        ...     event=event,
        ...     distance=distance_5k
        ... )
        >>> registration.confirm_registration()
        >>> registration.status
        'confirmed'
    """

    STATUS_CHOICES = (
        ('pending_payment', 'Pending Payment'),
        ('confirmed', 'Confirmed'),
        ('cancelled', 'Cancelled'),
        ('refunded', 'Refunded'),
    )

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier for the registration"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        help_text="The user who registered for the event"
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name='registrations',
        help_text="The event being registered for"
    )
    distance = models.ForeignKey(
        Distance,
        on_delete=models.CASCADE,
        help_text="The chosen distance for this registration"
    )

    # Registration status
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending_payment',
        help_text="Current status of the registration"
    )
    registration_date = models.DateTimeField(
        auto_now_add=True,
        help_text="When the registration was created"
    )
    confirmation_date = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the registration was confirmed"
    )

    # Registration extras
    notes = models.TextField(
        blank=True,
        help_text="Additional notes from the participant"
    )
    public_participation = models.BooleanField(
        default=True,
        help_text="Whether to show user in participants list"
    )
    receive_notifications = models.BooleanField(
        default=True,
        help_text="Whether user wants to receive event notifications"
    )

    # Registration number/bib
    registration_number = models.CharField(
        max_length=20,
        blank=True,
        help_text="Unique registration/bib number"
    )
    has_completed = models.BooleanField(
        default=False,
        help_text="Whether the user has completed the event"
    )

    class Meta:
        unique_together = ['user', 'event']
        verbose_name = "Event Registration"
        verbose_name_plural = "Event Registrations"

    def __str__(self):
        """Return string representation of the registration.

        Returns:
            str: User email and chosen distance.
        """
        return f"{self.user.email} - {self.distance}"

    def get_status(self):
        """Get the human-readable status of the registration.

        Returns:
            str: Human-readable status string.
        """
        return dict(self.STATUS_CHOICES)[self.status]

    def confirm_registration(self):
        """Confirm the registration after successful payment.

        Updates the status to 'confirmed' and sets the confirmation date.
        Generates a registration number if not already present.

        Logs:
            Info level when registration is confirmed.
        """
        old_status = self.status
        self.status = 'confirmed'
        self.confirmation_date = timezone.now()

        if not self.registration_number:
            self.generate_registration_number()

        self.save()

        logger.info(f"Registration confirmed: {self.user.email} for '{self.event.name}' "
                    f"(#{self.registration_number}) - Previous status: {old_status}")

    def cancel_registration(self):
        """Cancel the registration.

        Updates the status to 'cancelled'.

        Logs:
            Info level when registration is cancelled.
        """
        old_status = self.status
        self.status = 'cancelled'
        self.save()

        logger.info(f"Registration cancelled: {self.user.email} for '{self.event.name}' "
                    f"- Previous status: {old_status}")

    def generate_registration_number(self):
        """Generate a unique registration number based on distance.

        Creates a registration number in the format: [distance_code][sequential_number]
        where distance_code is a 2-digit distance identifier and sequential_number
        is a 3-digit counter for this distance in this event.

        Returns:
            str: The generated registration number.

        Logs:
            Debug level when registration number is generated.
        """
        if not self.registration_number:
            # Get the distance value as an integer
            distance_value = int(self.distance.distance_km)
            distance_code = f"{distance_value:02d}"[:2]

            # Count existing registrations for this distance to generate sequential number
            existing_count = EventRegistration.objects.filter(
                event=self.event,
                distance=self.distance,
            ).exclude(id=self.id).count()

            # Create the registration number: distance code + sequential number
            self.registration_number = f"{distance_code}{existing_count + 1:03d}"
            self.save()

            logger.debug(f"Generated registration number {self.registration_number} "
                         f"for {self.user.email} in '{self.event.name}'")

        return self.registration_number

    @property
    def has_result(self):
        """Check if user has submitted a result for this registration.

        Returns:
            bool: True if a result has been submitted, False otherwise.
        """
        return hasattr(self, 'event_result')

    def result_status(self):
        """Get the status of the submitted result.

        Returns:
            str or None: The result status if a result exists, None otherwise.
        """
        if self.has_result:
            return self.event_result.status
        return None

class UserActivity(models.Model):
    """Model representing a running activity submitted by a user.

    This model stores running activities that users submit as proof of their
    event participation. Activities can come from external sources like Strava
    or be manually entered with screenshot proof.

    Attributes:
        id (UUID): Unique identifier for the activity.
        user (ForeignKey): The user who performed the activity.
        source (str): Source of the activity data (strava, manual, etc.).
        external_id (str): ID from external service if applicable.
        distance_km (Decimal): Distance covered in kilometers.
        time_duration (timedelta): Total time duration of the activity.
        event_time_trimmed (timedelta): Event-specific time (may be trimmed to event window).
        start_time (datetime): When the activity started.
        end_time (datetime): When the activity ended.
        screenshot (ImageField): Screenshot proof for manual entries.
        created_at (datetime): When the activity record was created.
        updated_at (datetime): When the activity record was last updated.
        notes (str): Additional notes about the activity.

    Example:
        >>> activity = UserActivity.objects.create(
        ...     user=user,
        ...     source='strava',
        ...     distance_km=Decimal('5.2'),
        ...     time_duration=timedelta(minutes=25, seconds=30),
        ...     start_time=timezone.now()
        ... )
    """

    ACTIVITY_SOURCES = [
        ('strava', 'Strava'),
        ('garmin', 'Garmin'),
        ('polar', 'Polar'),
        ('manual', 'Manual Entry'),
    ]

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier for the activity"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='user_activity',
        help_text="The user who performed this activity"
    )

    # Activity details
    source = models.CharField(
        max_length=20,
        choices=ACTIVITY_SOURCES,
        help_text="Source of the activity data"
    )
    external_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="ID from external service (Strava, Garmin, etc.)"
    )
    distance_km = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        help_text="Distance covered in kilometers"
    )
    time_duration = models.DurationField(
        help_text="Total time duration of the activity",
        default=timedelta(0)
    )
    event_time_trimmed = models.DurationField(
        help_text="Event-specific time (may be trimmed to event window)",
        default=timedelta(0)
    )

    # Timing
    start_time = models.DateTimeField(
        help_text="When the activity started"
    )
    end_time = models.DateTimeField(
        help_text="When the activity ended"
    )

    # For manual uploads
    screenshot = models.ImageField(
        upload_to='activity_screenshots/',
        blank=True,
        null=True,
        help_text="Screenshot proof for manual entries"
    )

    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    notes = models.TextField(
        blank=True,
        help_text="Additional notes about the activity"
    )

    class Meta:
        verbose_name = "User Activity"
        verbose_name_plural = "User Activities"
        ordering = ['-created_at']

    def __str__(self):
        """Return string representation of the activity.

        Returns:
            str: User email, source, distance, and duration.
        """
        return f"{self.user.email} - {self.source} - {self.distance_km}km - {self.time_duration}"

    def save(self, *args, **kwargs):
        """Save the activity instance with logging.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Logs:
            Info level when a new activity is created or updated.
        """
        is_new = self.pk is None

        # Calculate end_time if not provided
        if not self.end_time and self.start_time and self.time_duration:
            self.end_time = self.start_time + self.time_duration

        super().save(*args, **kwargs)

        if is_new:
            logger.info(f"New activity created: {self.user.email} - {self.source} "
                        f"({self.distance_km}km in {self.time_duration})")
        else:
            logger.info(f"Activity updated: {self.user.email} - {self.source} "
                        f"({self.distance_km}km)")

    def clean(self):
        """Validate the activity model fields.

        Raises:
            ValidationError: If validation fails for any field.
        """
        errors = {}

        if self.distance_km <= 0:
            errors['distance_km'] = "Distance must be greater than 0"

        if self.time_duration <= timedelta(0):
            errors['time_duration'] = "Time duration must be positive"

        if self.start_time and self.end_time and self.start_time >= self.end_time:
            errors['end_time'] = "End time must be after start time"

        if self.source == 'manual' and not self.screenshot:
            errors['screenshot'] = "Screenshot is required for manual entries"

        if errors:
            raise ValidationError(errors)

    @property
    def pace_per_km(self):
        """Calculate the pace per kilometer.

        Returns:
            timedelta: Pace per kilometer, or zero if distance is zero.
        """
        if self.distance_km > 0:
            total_seconds = self.time_duration.total_seconds()
            pace_seconds = total_seconds / float(self.distance_km)
            return timedelta(seconds=pace_seconds)
        return timedelta(0)

    @property
    def pace_formatted(self):
        """Return a nicely formatted pace string.

        Returns:
            str: Formatted pace string (e.g., "5:30 min/km") or "N/A" if no distance.
        """
        if self.distance_km <= 0:
            return "N/A"

        pace = self.pace_per_km
        minutes, seconds = divmod(int(pace.total_seconds()), 60)
        return f"{minutes}:{seconds:02d} min/km"

class StravaActivity(models.Model):
    """Model representing an activity imported from Strava.

    This model stores detailed information about running activities imported
    from a user's connected Strava account.

    Attributes:
        strava_account (ForeignKey): The connected Strava account.
        activity_id (int): Unique Strava activity ID.
        name (str): Name/title of the activity in Strava.
        type (str): Type of activity (Run, Walk, etc.).
        start_date (datetime): When the activity started.
        distance (float): Distance covered in meters (Strava format).
        moving_time (int): Moving time in seconds.
        elapsed_time (int): Total elapsed time in seconds.
        is_private (bool): Whether the activity is marked private in Strava.
        created_at (datetime): When this record was created.

    Example:
        >>> strava_activity = StravaActivity.objects.create(
        ...     strava_account=strava_account,
        ...     activity_id=12345678,
        ...     name="Morning Run",
        ...     type="Run",
        ...     distance=5200.0,  # meters
        ...     moving_time=1530   # seconds
        ... )
    """
    strava_account = models.ForeignKey(
        StravaAccount,
        on_delete=models.CASCADE,
        help_text="The connected Strava account"
    )
    activity_id = models.BigIntegerField(
        unique=True,
        help_text="Unique Strava activity ID"
    )
    name = models.CharField(
        max_length=255,
        help_text="Name/title of the activity in Strava"
    )
    type = models.CharField(
        max_length=50,
        help_text="Type of activity (Run, Walk, Ride, etc.)"
    )
    start_date = models.DateTimeField(
        help_text="When the activity started"
    )
    distance = models.FloatField(
        help_text="Distance covered in meters (Strava format)"
    )
    moving_time = models.IntegerField(
        help_text="Moving time in seconds"
    )
    elapsed_time = models.IntegerField(
        help_text="Total elapsed time in seconds"
    )
    is_private = models.BooleanField(
        default=False,
        help_text="Whether the activity is marked private in Strava"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="When this record was created"
    )

    class Meta:
        verbose_name = "Strava Activity"
        verbose_name_plural = "Strava Activities"
        ordering = ['-start_date']

    def __str__(self):
        """Return string representation of the Strava activity.

        Returns:
            str: Activity name and ID.
        """
        return f"{self.name} - {self.activity_id}"

    def save(self, *args, **kwargs):
        """Save the Strava activity instance with logging.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Logs:
            Info level when a new Strava activity is imported.
        """
        is_new = self.pk is None
        super().save(*args, **kwargs)

        if is_new:
            distance_km = self.distance  # Convert to km
            logger.info(f"Strava activity imported: {self.strava_account.user.email} "
                        f"- '{self.name}' ({distance_km:.2f}km, ID: {self.activity_id})")

    @property
    def distance_km(self):
        """Return distance in kilometers.

        Returns:
            float: Distance in kilometers.
        """
        return self.distance / 1000

    @property
    def moving_time_formatted(self):
        """Return formatted moving time.

        Returns:
            str: Formatted time string (e.g., "25:30", "1:25:30").
        """
        hours, remainder = divmod(self.moving_time, 3600)
        minutes, seconds = divmod(remainder, 60)

        if hours > 0:
            return f"{hours}:{minutes:02d}:{seconds:02d}"
        else:
            return f"{minutes}:{seconds:02d}"

    def to_user_activity(self, user):
        """Convert this Strava activity to a UserActivity instance.

        Args:
            user: The user to associate the activity with.

        Returns:
            UserActivity: A new UserActivity instance based on this Strava activity.
        """
        return UserActivity(
            user=user,
            source='strava',
            external_id=str(self.activity_id),
            distance_km=Decimal(str(self.distance_km)),
            time_duration=timedelta(seconds=self.moving_time),
            event_time_trimmed=timedelta(seconds=self.moving_time),
            start_time=self.start_date,
            end_time=self.start_date + timedelta(seconds=self.elapsed_time),
            notes=f"Imported from Strava: {self.name}"
        )

class EventResult(models.Model):
    """Model storing results submitted by users for running events.

    This model represents the final results of a user's participation in a mystery
    running event, including their completion time, distance, and verification status.

    Attributes:
        verification_status (str): Current verification status of the result.
        verified_by (ForeignKey): Admin user who verified the result.
        verification_notes (str): Notes from the verification process.
        registration (OneToOneField): The event registration this result belongs to.
        user_activity (OneToOneField): The activity data supporting this result.
        net_time_seconds (int): Net completion time in seconds.
        gross_time_seconds (int): Gross completion time in seconds.
        distance (float): Distance completed in kilometers.
        submitted_at (datetime): When the result was submitted.
        updated_at (datetime): When the result was last updated.
        status (str): Completion status (completed, dnf, etc.).
        notes (str): Additional notes about the result.
        is_public (bool): Whether the result is visible to other participants.

    Properties:
        net_time: Net time as a timedelta object.
        gross_time: Gross time as a timedelta object.
        net_time_formatted: Human-readable net time string.
        gross_time_formatted: Human-readable gross time string.
        pace: Pace as a timedelta object (per kilometer).
        pace_formatted: Human-readable pace string.

    Example:
        >>> result = EventResult.objects.create(
        ...     registration=registration,
        ...     user_activity=activity,
        ...     net_time_seconds=1530,  # 25:30
        ...     gross_time_seconds=1530,
        ...     distance=5.0
        ... )
        >>> result.pace_formatted
        '5:06 min/km'
    """
    STATUS_CHOICES = (
        ('completed', 'Completed'),
        ('dnf', 'Did Not Finish'),
        ('partial', 'Partial Completion'),
        ('disqualified', 'Disqualified'),
    )

    VERIFICATION_STATUS = [
        ('pending', 'Pending Review'),
        ('verified', 'Verified'),
        ('rejected', 'Rejected'),
    ]

    # Verification
    verification_status = models.CharField(
        max_length=20,
        choices=VERIFICATION_STATUS,
        default='pending',
        help_text="Current verification status of the result"
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_activities',
        help_text="Admin user who verified the result"
    )
    verification_notes = models.TextField(
        blank=True,
        help_text="Notes from the verification process"
    )

    # Relationships
    registration = models.OneToOneField(
        EventRegistration,
        on_delete=models.CASCADE,
        related_name='event_result',
        null=True,
        blank=True,
        help_text="The event registration this result belongs to"
    )
    user_activity = models.OneToOneField(
        UserActivity,
        on_delete=models.CASCADE,
        related_name='event_result',
        null=True,
        blank=True,
        help_text="The activity data supporting this result"
    )

    # Time and distance data
    net_time_seconds = models.PositiveIntegerField(
        help_text="Net completion time in seconds"
    )
    gross_time_seconds = models.PositiveIntegerField(
        help_text="Gross completion time in seconds"
    )
    distance = models.FloatField(
        help_text="Distance completed in kilometers"
    )

    # Metadata
    submitted_at = models.DateTimeField(
        auto_now_add=True,
        help_text="When the result was submitted"
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="When the result was last updated"
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='completed',
        help_text="Completion status of the result"
    )
    notes = models.TextField(
        blank=True,
        help_text="Additional notes about the result"
    )
    is_public = models.BooleanField(
        default=True,
        help_text="Whether this result is visible to other participants"
    )

    class Meta:
        ordering = ['gross_time_seconds']
        verbose_name = "Event Result"
        verbose_name_plural = "Event Results"

    def __str__(self):
        """Return string representation of the result.

        Returns:
            str: Username, event name, and formatted gross time.
        """
        user_name = self.registration.user.username if self.registration else "Unknown"
        event_name = self.registration.event.name if self.registration else "Unknown Event"
        return f"{user_name} - {event_name} - {self.gross_time_formatted}"

    def save(self, *args, **kwargs):
        """Save the result instance with logging.

        Args:
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Logs:
            Info level when a new result is submitted or verification status changes.
        """
        is_new = self.pk is None
        old_verification_status = None

        if not is_new:
            old_instance = EventResult.objects.get(pk=self.pk)
            old_verification_status = old_instance.verification_status

        super().save(*args, **kwargs)

        if is_new:
            user_email = self.registration.user.email if self.registration else "Unknown"
            event_name = self.registration.event.name if self.registration else "Unknown Event"
            logger.info(f"New result submitted: {user_email} for '{event_name}' "
                        f"- {self.distance}km in {self.gross_time_formatted} "
                        f"(Status: {self.status})")
        elif old_verification_status != self.verification_status:
            user_email = self.registration.user.email if self.registration else "Unknown"
            event_name = self.registration.event.name if self.registration else "Unknown Event"
            logger.info(f"Result verification changed: {user_email} for '{event_name}' "
                        f"from {old_verification_status} to {self.verification_status}")

    def clean(self):
        """Validate the result model fields.

        Raises:
            ValidationError: If validation fails for any field.
        """
        errors = {}

        if self.net_time_seconds <= 0:
            errors['net_time_seconds'] = "Net time must be positive"

        if self.gross_time_seconds <= 0:
            errors['gross_time_seconds'] = "Gross time must be positive"

        if self.net_time_seconds > self.gross_time_seconds:
            errors['net_time_seconds'] = "Net time cannot be greater than gross time"

        if self.distance <= 0:
            errors['distance'] = "Distance must be greater than 0"

        if errors:
            raise ValidationError(errors)

    def verify_result(self, verified_by, notes=""):
        """Verify the result.

        Args:
            verified_by: The user (admin) who is verifying the result.
            notes (str): Optional verification notes.

        Logs:
            Info level when result is verified.
        """
        self.verification_status = 'verified'
        self.verified_by = verified_by
        self.verification_notes = notes
        self.save()

        user_email = self.registration.user.email if self.registration else "Unknown"
        event_name = self.registration.event.name if self.registration else "Unknown Event"
        logger.info(f"Result verified by {verified_by.email}: {user_email} for '{event_name}'")

    def reject_result(self, verified_by, notes=""):
        """Reject the result.

        Args:
            verified_by: The user (admin) who is rejecting the result.
            notes (str): Required rejection notes.

        Logs:
            Warning level when result is rejected.
        """
        self.verification_status = 'rejected'
        self.verified_by = verified_by
        self.verification_notes = notes
        self.save()

        user_email = self.registration.user.email if self.registration else "Unknown"
        event_name = self.registration.event.name if self.registration else "Unknown Event"
        logger.warning(f"Result rejected by {verified_by.email}: {user_email} for '{event_name}' "
                       f"- Reason: {notes}")

    @property
    def net_time(self):
        """Return the net time as a timedelta object.

        Returns:
            timedelta: Net completion time.
        """
        return timedelta(seconds=self.net_time_seconds)

    @property
    def gross_time(self):
        """Return the gross time as a timedelta object.

        Returns:
            timedelta: Gross completion time.
        """
        return timedelta(seconds=self.gross_time_seconds)

    @property
    def net_time_formatted(self):
        """Return a nicely formatted net time string.

        Returns:
            str: Formatted time string (e.g., "1h 23m 45s", "23m 45s", "45s").
        """
        hours, remainder = divmod(self.net_time_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)

        if hours > 0:
            return f"{hours}h {minutes}m {seconds}s"
        elif minutes > 0:
            return f"{minutes}m {seconds}s"
        else:
            return f"{seconds}s"

    @property
    def gross_time_formatted(self):
        """Return a nicely formatted gross time string.

        Returns:
            str: Formatted time string (e.g., "1h 23m 45s", "23m 45s", "45s").
        """
        hours, remainder = divmod(self.gross_time_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)

        if hours > 0:
            return f"{hours}h {minutes}m {seconds}s"
        elif minutes > 0:
            return f"{minutes}m {seconds}s"
        else:
            return f"{seconds}s"

    @property
    def pace(self):
        """Return the pace in minutes per kilometer as a timedelta.

        Returns:
            timedelta: Pace per kilometer, or zero timedelta if distance is zero.
        """
        if self.distance > 0:
            pace_seconds = self.net_time_seconds / self.distance
            return timedelta(seconds=pace_seconds)
        return timedelta(0)

    @property
    def pace_formatted(self):
        """Return a nicely formatted pace string (minutes per kilometer).

        Returns:
            str: Formatted pace string (e.g., "5:30 min/km") or "N/A" if no distance.
        """
        if self.distance <= 0:
            return "N/A"

        pace_seconds = self.net_time_seconds / self.distance
        minutes, seconds = divmod(int(pace_seconds), 60)

        return f"{minutes}:{seconds:02d} min/km"

def proof_file_path(instance, filename):
    """Generate a unique file path for proof uploads.

    Creates a structured file path that organizes proof files by event and user,
    with timestamps to ensure uniqueness.

    Args:
        instance: The model instance (typically EventResult).
        filename (str): Original filename of the uploaded file.

    Returns:
        str: Generated file path in format: uploads/event_results/event_id/user_id_timestamp.ext

    Example:
        >>> path = proof_file_path(result_instance, "screenshot.jpg")
        >>> path
        'uploads/event_results/123/456_20231225_143022.jpg'
    """
    # Get file extension
    ext = filename.split('.')[-1] if '.' in filename else 'unknown'

    # Create path: uploads/event_results/event_id/user_id_timestamp.ext
    timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')

    # Safely get event and user IDs
    event_id = getattr(instance.event, 'id', 'unknown') if hasattr(instance, 'event') else 'unknown'
    user_id = getattr(instance.user, 'id', 'unknown') if hasattr(instance, 'user') else 'unknown'

    new_filename = f"{user_id}_{timestamp}.{ext}"
    return os.path.join('uploads', 'event_results', str(event_id), new_filename)
