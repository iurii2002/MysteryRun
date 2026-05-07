"""
Django signals for MysteryRun application.

This module contains signal handlers that automatically process running activities
and create event results when activities match mystery running event time windows.
It provides seamless integration between Strava imports and the mystery run workflow.

Key Features:
- Automatic UserActivity creation from Strava imports
- Mystery event time window matching for participation validation
- Automatic EventResult generation for qualifying activities
- Comprehensive logging for activity processing and event matching
- Error handling to prevent signal failures from breaking workflows

Business Logic:
- Only running activities (Run, Trail Run) are processed
- Activities must fall within triggered mystery event time windows
- Distance requirements must be met for event participation
- Strava activities are auto-verified, manual activities require review
- Multiple event matches are supported for overlapping time windows

Integration:
- Works with Strava webhook imports and manual activity submissions
- Integrates with event registration and verification workflows
- Supports the mystery running concept of unknown event start times
"""

import logging
from django.db.models.signals import post_save
from django.db.models import F, DurationField
from django.db.models.functions import Cast
from django.dispatch import receiver
from datetime import timedelta, datetime
from django.utils import timezone

from apps.runs.models import Event, UserActivity, StravaActivity, EventRegistration, EventResult

# Configure logger for runs signal operations
logger = logging.getLogger(__name__)


def parse_strava_datetime(date_str):
    """Convert Strava datetime string to Django-compatible datetime"""
    return datetime.fromisoformat(date_str.replace('Z', '+00:00'))

@receiver(post_save, sender=StravaActivity)
def create_user_activity_based_on_strava(sender, instance, created, **kwargs):
    """Automatically create UserActivity from newly imported Strava activities.

    This signal handler triggers when a new StravaActivity is saved and automatically
    creates a corresponding UserActivity record for running activities. This enables
    unified activity tracking regardless of whether data comes from Strava or manual entry.

    Args:
        sender (Model): The StravaActivity model class that sent the signal.
        instance (StravaActivity): The specific StravaActivity instance that was saved.
        created (bool): True if this is a new record, False if it's an update.
        **kwargs: Additional keyword arguments from the signal.

    Business Logic:
        - Only processes newly created records (created=True)
        - Only processes 'Run' and 'Trail Run' activity types
        - Converts Strava's moving_time to duration and distance from meters to kilometers
        - Uses get_or_create to prevent duplicate UserActivity records
        - Sets source as 'strava' for automatic identification

    Data Transformation:
        - distance: Converted from meters (Strava format) to kilometers
        - time_duration: Converted from moving_time seconds to timedelta
        - external_id: Uses Strava activity_id for unique identification
        - start/end times: Calculated from start_date and moving_time

    Side Effects:
        Creates a new UserActivity record in the database if conditions are met.
        This UserActivity may trigger additional signals that create EventResult records.

    Error Handling:
        Comprehensive error handling with detailed logging to prevent signal failures
        from breaking the Strava import workflow. Errors are logged but don't propagate.

    Logging:
        - INFO: Successful UserActivity creation with metrics
        - WARNING: Filtered activities (non-running types, updates)
        - ERROR: Failed activity processing with full error details
        - DEBUG: Detailed activity processing steps

    Performance Considerations:
        - get_or_create prevents duplicate processing
        - Signal only processes new records to avoid unnecessary work
        - Minimal database queries for efficient processing
    """
    # Log signal trigger for monitoring
    logger.debug(
        f"StravaActivity post_save signal triggered - "
        f"Activity ID: {instance.activity_id}, "
        f"Type: {instance.type}, "
        f"Created: {created}, "
        f"User: {instance.strava_account.user.email}"
    )

    # Only process newly created records
    if not created:
        logger.debug(
            f"Skipping StravaActivity update (not new) - "
            f"Activity ID: {instance.activity_id}"
        )
        return

    # Only process running activities
    if instance.type not in ['Run', 'Trail Run']:
        logger.info(
            f"Skipping non-running Strava activity - "
            f"Activity ID: {instance.activity_id}, "
            f"Type: {instance.type}, "
            f"User: {instance.strava_account.user.email}"
        )
        return

    try:
        # Convert Strava data to UserActivity format
        distance_km = instance.distance
        duration = timedelta(seconds=instance.moving_time)

        start_time = parse_strava_datetime(instance.start_date)
        end_time = start_time + duration
        user_email = instance.strava_account.user.email

        logger.info(
            f"Processing Strava running activity - "
            f"Activity ID: {instance.activity_id}, "
            f"User: {user_email}, "
            f"Distance: {distance_km:.2f}km, "
            f"Duration: {duration}, "
            f"Start: {start_time}"
        )

        # Create or get UserActivity record
        user_activity, activity_created = UserActivity.objects.get_or_create(
            user=instance.strava_account.user,
            source="strava",
            external_id=str(instance.activity_id),  # Use activity_id for unique identification
            defaults={
                'distance_km': distance_km,  # Strava might gie distance in meters
                'time_duration': duration,
                'start_time': start_time,
                'end_time': end_time,
                'screenshot': "",  # No screenshot for Strava activities
                'notes': f"Imported from Strava: {instance.name}, Activity ID: {instance.activity_id}",
                'created_at': instance.created_at,
                'updated_at': timezone.now(),
            }
        )

        if activity_created:
            logger.info(
                f"UserActivity created from Strava - "
                f"Activity ID: {instance.activity_id}, "
                f"User: {user_email}, "
                f"UserActivity ID: {user_activity.pk}, "
                f"Distance: {distance_km:.2f}km, "
                f"Pace: {(duration.total_seconds() / distance_km / 60):.2f} min/km"
            )

        else:
            logger.warning(
                f"Duplicate Strava activity detected - "
                f"Activity ID: {instance.activity_id}, "
                f"User: {user_email}, "
                f"Existing UserActivity ID: {user_activity.pk}"
            )

    except Exception as err:
        logger.error(
            f"Failed to create UserActivity from Strava - "
            f"Activity ID: {instance.activity_id}, "
            f"User: {instance.strava_account.user.email}, "
            f"Error: {str(err)}",
            exc_info=True
        )


@receiver(post_save, sender=UserActivity)
def create_event_result_if_matches(sender, instance, created, **kwargs):
    """Automatically create EventResult if activity matches mystery event time windows.

    This signal handler checks if a newly created UserActivity falls within any active
    mystery running event time windows. If a match is found and the user is registered
    for that event, it automatically creates an EventResult record.

    Args:
        sender (Model): The UserActivity model class that sent the signal.
        instance (UserActivity): The specific UserActivity instance that was saved.
        created (bool): True if this is a new record, False if it's an update.
        **kwargs: Additional keyword arguments from the signal.

    Matching Logic:
        1. Finds confirmed registrations for the user
        2. Uses complex query with annotations to calculate event end times
        3. Checks if activity started after event trigger time
        4. Checks if activity ended before event window closes
        5. Verifies activity distance meets minimum requirement for registered distance
        6. Creates EventResult with appropriate verification status

    Time Window Calculation:
        - event_end_time = trigger_time + (event_running_window * 1 day)
        - Activity must start >= trigger_time
        - Activity must end <= event_end_time

    Verification Status Logic:
        - Strava activities get 'verified' status automatically with detailed notes
        - Manual activities get 'pending' status for admin verification
        - Auto-verification based on trusted data source (Strava API)

    Distance Validation:
        - Activity distance must be >= registered distance requirement
        - Allows activities longer than registered distance (overachievement)
        - Supports multiple distance categories in single event

    Time Calculations:
        - net_time_seconds: Uses activity duration (event_time_trimmed if available)
        - gross_time_seconds: Calculated from event trigger to activity completion
        - Represents total time from mystery event start to finish

    Side Effects:
        May create one or more EventResult records if activity matches multiple event windows.
        Uses get_or_create to prevent duplicate results for the same registration/activity pair.

    Error Handling:
        Comprehensive error handling with detailed logging to prevent signal failures.
        Processing errors don't prevent the UserActivity from being saved.

    Logging:
        - INFO: Event matches, result creation, verification decisions
        - WARNING: Distance mismatches, failed event matches
        - ERROR: Result creation failures with full context
        - DEBUG: Detailed matching logic and time calculations

    Performance Optimization:
        - Single query to find matching registrations with annotations
        - Efficient time window calculations using database functions
        - get_or_create prevents duplicate result creation
    """
    # Log signal trigger for monitoring
    logger.debug(
        f"UserActivity post_save signal triggered - "
        f"Activity ID: {instance.pk}, "
        f"Source: {instance.source}, "
        f"Created: {created}, "
        f"User: {instance.user.email}"
    )

    # Only process newly created activities
    if not created:
        logger.debug(
            f"Skipping UserActivity update (not new) - "
            f"Activity ID: {instance.pk}"
        )
        return

    try:
        # Find matching event registrations with time window calculations
        registrations = EventRegistration.objects.annotate(
            event_end_time=F('event__trigger_time') + Cast(
                F('event__event_running_window') * timedelta(days=1),
                DurationField()
            )
        ).filter(
            user=instance.user,
            status='confirmed',
            event__trigger_time__lte=instance.start_time,  # Activity started after event trigger
            event_end_time__gte=instance.end_time,  # Activity ended before event window closes
        ).select_related('event', 'distance')

        registration_count = registrations.count()

        logger.info(
            f"Checking UserActivity for event matches - "
            f"Activity ID: {instance.pk}, "
            f"User: {instance.user.email}, "
            f"Source: {instance.source}, "
            f"Distance: {instance.distance_km}km, "
            f"Start: {instance.start_time}, "
            f"End: {instance.end_time}, "
            f"Potential matches: {registration_count}"
        )

        if registration_count == 0:
            logger.debug(
                f"No matching event registrations found - "
                f"Activity ID: {instance.pk}, "
                f"User: {instance.user.email}"
            )
            return

        # Process each matching registration
        results_created = 0

        for registration in registrations:
            logger.debug(
                f"Evaluating registration match - "
                f"Activity ID: {instance.pk}, "
                f"Event: {registration.event.name}, "
                f"Required distance: {registration.distance.distance_km}km, "
                f"Activity distance: {instance.distance_km}km"
            )

            # Check if activity distance meets minimum requirement
            if instance.distance_km >= registration.distance.distance_km:
                try:
                    # Calculate timing metrics
                    gross_time_delta = instance.end_time - registration.event.trigger_time

                    # Determine verification status based on source
                    verification_status = 'pending'
                    verification_notes = f'Manual activity submitted via {instance.source}'

                    if instance.source == 'strava':
                        verification_status = 'verified'
                        verification_notes = (
                            f'Auto-verified Strava activity (ID: {instance.external_id}). '
                            f'Activity: {instance.notes[:100] if instance.notes else "Imported from Strava"}'
                        )

                    def calculate_trimmed_time():
                        overrun_times = float(instance.distance_km) / float(registration.distance.distance_km)
                        return instance.time_duration.total_seconds() / overrun_times

                    # Use event_time_trimmed if available, otherwise use calculate as portion of total time
                    net_time_seconds = (
                        instance.event_time_trimmed.total_seconds()
                        if instance.event_time_trimmed
                        else calculate_trimmed_time()
                    )

                    logger.info(
                        f"Creating EventResult for matched activity - "
                        f"Activity ID: {instance.pk}, "
                        f"User: {instance.user.email}, "
                        f"Event: {registration.event.name}, "
                        f"Distance: {registration.distance.distance_km}km, "
                        f"Net time: {net_time_seconds}s, "
                        f"Gross time: {gross_time_delta.total_seconds()}s, "
                        f"Verification: {verification_status}"
                    )

                    # Create EventResult if it doesn't exist
                    result, result_created = EventResult.objects.get_or_create(
                        registration=registration,
                        user_activity=instance,
                        defaults={
                            'distance': float(registration.distance.distance_km),
                            'submitted_at': instance.created_at,
                            'updated_at': instance.updated_at,
                            'net_time_seconds': int(net_time_seconds),
                            'gross_time_seconds': int(gross_time_delta.total_seconds()),
                            'verification_status': verification_status,
                            'verification_notes': verification_notes,
                            'status': 'completed',
                            'is_public': True,
                        }
                    )

                    if result_created:
                        registration.has_completed = True
                        registration.save(update_fields=['has_completed'])

                        results_created += 1

                        # Calculate pace for logging
                        pace_seconds = net_time_seconds / float(registration.distance.distance_km)
                        pace_minutes = pace_seconds / 60

                        logger.info(
                            f"EventResult created successfully - "
                            f"Result ID: {result.pk}, "
                            f"User: {instance.user.email}, "
                            f"Event: {registration.event.name}, "
                            f"Distance: {registration.distance.distance_km}km, "
                            f"Time: {result.net_time_formatted}, "
                            f"Pace: {pace_minutes:.2f} min/km, "
                            f"Verification: {verification_status}"
                        )

                        # Log performance analytics
                        logger.debug(
                            f"Performance analytics - "
                            f"Event: {registration.event.name}, "
                            f"User: {instance.user.email}, "
                            f"Source: {instance.source}, "
                            f"Distance: {registration.distance.distance_km}km, "
                            f"Pace: {pace_minutes:.2f} min/km"
                        )
                    else:
                        logger.warning(
                            f"Duplicate EventResult detected - "
                            f"Activity ID: {instance.pk}, "
                            f"Event: {registration.event.name}, "
                            f"Existing Result ID: {result.pk}"
                        )

                except Exception as err:
                    logger.error(
                        f"Failed to create EventResult - "
                        f"Activity ID: {instance.pk}, "
                        f"User: {instance.user.email}, "
                        f"Event: {registration.event.name}, "
                        f"Error: {str(err)}",
                        exc_info=True
                    )
            else:
                logger.warning(
                    f"Activity distance insufficient for event - "
                    f"Activity ID: {instance.pk}, "
                    f"User: {instance.user.email}, "
                    f"Event: {registration.event.name}, "
                    f"Required: {registration.distance.distance_km}km, "
                    f"Actual: {instance.distance_km}km"
                )

        # Log final processing summary
        if results_created > 0:
            logger.info(
                f"Activity processing completed - "
                f"Activity ID: {instance.pk}, "
                f"User: {instance.user.email}, "
                f"Results created: {results_created}, "
                f"Events matched: {registration_count}"
            )
        else:
            logger.info(
                f"Activity processed but no results created - "
                f"Activity ID: {instance.pk}, "
                f"User: {instance.user.email}, "
                f"Potential matches: {registration_count}"
            )

    except Exception as err:
        logger.error(
            f"Failed to process UserActivity for event matching - "
            f"Activity ID: {instance.pk}, "
            f"User: {instance.user.email}, "
            f"Error: {str(err)}",
            exc_info=True
        )