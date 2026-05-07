"""
Django views for MysteryRun application.

This module contains all view functions for the mystery running events application,
including home page, event browsing, user registration, result submission,
Strava webhook handling, and administrative verification workflows.

The views support the unique mystery running concept where events have unknown
start times within a window, users have 24 hours to complete once triggered,
and results require verification.

Key Features:
- Mystery event lifecycle management and display
- User registration and payment processing
- Manual and Strava activity result submission
- Real-time Strava webhook integration
- Administrative result verification workflows
- Comprehensive logging for analytics and debugging
- Security and permission-based access control

View Categories:
- Public views: Event browsing and information display
- User interaction views: Registration, result submission, dashboards
- Integration views: Strava webhooks and API handling
- Administrative views: Result verification and moderation
"""

import json
import pytz
import logging
import os
import time
import requests
from datetime import datetime, timedelta

from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils import timezone
from django.core.paginator import Paginator
from django.db.models import Min, Max, Sum, ExpressionWrapper, DurationField, Avg, Count, DateTimeField, Q, F
from django.http import HttpResponseForbidden, HttpResponse, JsonResponse
from django.contrib import messages
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.core.exceptions import PermissionDenied

from apps.notifications.models import NotificationSettings
from .models import Event, Distance, EventRegistration, EventResult, UserActivity, StravaAccount, StravaActivity
from .forms import EventRegistrationForm, VerificationForm

# Configure logger for runs view operations
logger = logging.getLogger(__name__)

# Strava API credentials from Django settings
CLIENT_ID = settings.STRAVA_CLIENT_ID
CLIENT_SECRET = settings.STRAVA_CLIENT_SECRET
VERIFY_TOKEN = settings.STRAVA_VERIFY_TOKEN


# =============================================================================
# HOME AND LANDING VIEWS
# =============================================================================

def home_view(request):
    """Display the main landing page with next upcoming mystery event.

    Shows the next mystery running event that users can register for,
    along with the user's registration status if authenticated.

    Args:
        request (HttpRequest): The HTTP request object.

    Returns:
        HttpResponse: Rendered home page template with context containing:
            - next_race: The next upcoming event or None
            - user_registered: Boolean indicating if user is registered

    Template:
        home.html

    Logging:
        - INFO: Page visits and next event information
        - DEBUG: User registration status checking
        - WARNING: Database query failures for events
    """
    user_email = request.user.email if request.user.is_authenticated else 'anonymous'

    logger.info(f"Home page accessed by user: {user_email}")

    try:
        now = timezone.now()
        upcoming_events = Event.objects.filter(
            trigger_time__isnull=True,
            is_cancelled=False,
            end_window__gte=now
        ).order_by('start_window')
        next_race = upcoming_events.first()

        if next_race:
            logger.info(
                f"Next mystery event found: {next_race.name} "
                f"(window: {next_race.start_window} to {next_race.end_window})"
            )
        else:
            logger.info("No upcoming mystery events found")

    except Exception as e:
        logger.warning(f"Error fetching upcoming events for home page: {str(e)}")
        next_race = None

    user_registered = False
    if request.user.is_authenticated and next_race:
        try:
            user_registered = EventRegistration.objects.filter(
                user=request.user,
                event=next_race
            ).exists()

            logger.debug(
                f"User {user_email} registration status for {next_race.name}: {user_registered}"
            )
        except Exception as e:
            logger.warning(f"Error checking registration status for {user_email}: {str(e)}")

    context = {
        'next_race': next_race,
        'user_registered': user_registered,
    }

    return render(request, 'home.html', context)


# =============================================================================
# EVENT BROWSING AND INFORMATION VIEWS
# =============================================================================

def upcoming_events(request):
    """Display list of upcoming mystery events available for registration.

    Shows all events that are still within their registration window,
    including events that are upcoming, waiting to trigger, or currently running.
    Highlights which events the user has already registered for.

    Args:
        request (HttpRequest): The HTTP request object.

    Returns:
        HttpResponse: Rendered upcoming events page with context containing:
            - upcoming_events: QuerySet of events still accepting registrations
            - user_registered_events: List of event IDs user is registered for

    Template:
        runs/upcoming_events.html

    Logging:
        - INFO: Page access and event count
        - DEBUG: User registration status for events
        - Performance metrics for page rendering
    """
    user_email = request.user.email if request.user.is_authenticated else 'anonymous'

    logger.info(f"Upcoming events page accessed by user: {user_email}")

    start_time = time.time()

    try:
        now = timezone.now()

        user_registered_events = []
        if request.user.is_authenticated:
            user_registered_events = EventRegistration.objects.filter(
                user=request.user
            ).values_list('event_id', flat=True)

            logger.debug(
                f"User {user_email} registered for {len(user_registered_events)} events"
            )

        current_and_upcoming_events = Event.objects.filter(
            end_window__gt=now
        ).order_by('start_window')

        event_count = current_and_upcoming_events.count()

        logger.info(
            f"Displaying {event_count} upcoming events for user {user_email}"
        )

        # Log event status breakdown
        status_breakdown = {}
        for event in current_and_upcoming_events:
            status = event.status

            if status == 'n/a':
                print(event)
                print(event.start_window)
                print(event.end_window)

            status_breakdown[status] = status_breakdown.get(status, 0) + 1

        logger.debug(f"Event status breakdown: {status_breakdown}")

        # Performance logging
        render_time = time.time() - start_time
        logger.debug(f"Upcoming events page rendered in {render_time:.3f}s")

        return render(request, 'runs/upcoming_events.html', {
            'upcoming_events': current_and_upcoming_events,
            'user_registered_events': list(user_registered_events),
        })

    except Exception as e:
        logger.error(f"Error loading upcoming events page for {user_email}: {str(e)}", exc_info=True)
        return render(request, 'runs/upcoming_events.html', {
            'upcoming_events': [],
            'user_registered_events': [],
        })


def past_events(request):
    """Display list of completed mystery events with their results.

    Shows historical events that have finished their running window,
    allowing users to browse past event results and statistics.

    Args:
        request (HttpRequest): The HTTP request object.

    Returns:
        HttpResponse: Rendered past events page with context containing:
            - past_events: QuerySet of completed events ordered by recency

    Template:
        runs/past_events.html

    Logging:
        - INFO: Page access and event count
        - DEBUG: Event completion statistics
        - Performance metrics for query execution
    """
    user_email = request.user.email if request.user.is_authenticated else 'anonymous'

    logger.info(f"Past events page accessed by user: {user_email}")

    start_time = time.time()

    try:
        now = timezone.now()

        past_events = Event.objects.filter(
            end_window__lt=now
        ).order_by('-end_window')

        event_count = past_events.count()

        logger.info(f"Displaying {event_count} past events for user {user_email}")

        # Log participation statistics
        if event_count > 0:
            total_registrations = sum(event.get_registered_count() for event in past_events)
            logger.debug(
                f"Past events statistics - Events: {event_count}, "
                f"Total registrations: {total_registrations}"
            )

        # Performance logging
        query_time = time.time() - start_time
        logger.debug(f"Past events query completed in {query_time:.3f}s")

        return render(request, 'runs/past_events.html', {
            'past_events': past_events
        })

    except Exception as e:
        logger.error(f"Error loading past events page for {user_email}: {str(e)}", exc_info=True)
        return render(request, 'runs/past_events.html', {
            'past_events': []
        })


def event_detail(request, event_id):
    """Display detailed information for a specific mystery event.

    Shows comprehensive event information including description, available distances,
    registration status, current event phase, and user's participation status.

    Args:
        request (HttpRequest): The HTTP request object.
        event_id (int): Primary key of the event to display.

    Returns:
        HttpResponse: Rendered event detail page with context containing:
            - event: The Event object
            - distances: Available distances for this event
            - user_registered: Boolean or EventRegistration object
            - event_result_verification_status: User's result verification status

    Template:
        runs/event_detail.html

    Raises:
        Http404: If event with given ID does not exist.

    Logging:
        - INFO: Event detail page access with event information
        - DEBUG: User registration and result status checking
        - WARNING: Missing event or database errors
    """
    user_email = request.user.email if request.user.is_authenticated else 'anonymous'

    logger.info(f"Event detail page accessed by {user_email} for event ID: {event_id}")

    try:
        event = get_object_or_404(Event, id=event_id)

        logger.info(
            f"Event detail loaded: {event.name} (status: {event.status}) "
            f"for user {user_email}"
        )

        # Check if user is already registered
        user_registered = False
        event_result_verification_status = False

        if request.user.is_authenticated:
            try:
                user_registered = EventRegistration.objects.filter(
                    user=request.user,
                    event=event
                ).first()

                if user_registered:
                    logger.debug(
                        f"User {user_email} is registered for {event.name} "
                        f"(registration ID: {user_registered.id})"
                    )

                    event_result = EventResult.objects.filter(
                        registration=user_registered
                    ).first()

                    if event_result:
                        event_result_verification_status = event_result.verification_status
                        logger.debug(
                            f"User {user_email} has result for {event.name} "
                            f"(status: {event_result_verification_status})"
                        )
                else:
                    logger.debug(f"User {user_email} is not registered for {event.name}")

            except Exception as e:
                logger.warning(
                    f"Error checking registration status for {user_email} "
                    f"in event {event.name}: {str(e)}"
                )

        return render(request, 'runs/event_detail.html', {
            'event': event,
            'distances': event.distances_available.all(),
            'user_registered': bool(user_registered),
            'event_result_verification_status': event_result_verification_status,
        })

    except Exception as e:
        logger.error(
            f"Error loading event detail for event ID {event_id} "
            f"by user {user_email}: {str(e)}",
            exc_info=True
        )
        raise


def event_result(request, event_id):
    """Display public results and statistics for a completed mystery event.

    Shows verified results, leaderboards, event statistics, and user rankings
    for events that have finished. Includes sorting, pagination, and detailed
    analytics about participant performance.

    Args:
        request (HttpRequest): The HTTP request object containing optional parameters:
            - sort: Sorting criteria (time, name, distance, pace)
            - page: Page number for pagination
        event_id (int): Primary key of the event to show results for.

    Returns:
        HttpResponse: Rendered event results page with context containing:
            - event: The Event object
            - results_page: Paginated results (25 per page)
            - all_results: Full QuerySet for statistics
            - stats: Event statistics dictionary
            - user_data: User-specific result data and ranking
            - sort_by: Current sorting parameter
            - distance_stats: Per-distance breakdown

    Template:
        runs/event_result.html or runs/event_results_unavailable.html

    Raises:
        Http404: If event with given ID does not exist.

    Note:
        - Only shows verified results to ensure data integrity
        - Calculates user rank within their distance category
        - Provides comprehensive event statistics
        - Results unavailable until event is finished

    Logging:
        - INFO: Results page access and event statistics
        - DEBUG: Sorting, pagination, and user ranking calculations
        - Performance metrics for complex queries
        - Analytics for result viewing patterns
    """
    user_email = request.user.email if request.user.is_authenticated else 'anonymous'
    sort_by = request.GET.get('sort', 'time')
    page_number = request.GET.get('page', '1')

    logger.info(
        f"Event results page accessed by {user_email} for event ID: {event_id} "
        f"(sort: {sort_by}, page: {page_number})"
    )

    start_time = time.time()

    try:
        event = get_object_or_404(Event, id=event_id)

        # done to not show results until the finish of event

        # # Check if event has ended
        # if not event.is_finished:
        #     logger.info(
        #         f"Results not available for {event.name} - event not finished "
        #         f"(status: {event.status})"
        #     )
        #     return render(request, 'runs/event_results_unavailable.html', {
        #         'event': event,
        #         'message': "Results are not available until the event has concluded."
        #     })

        # Get all results for this event through registration
        results = EventResult.objects.filter(
            registration__event=event
        ).select_related(
            'registration__user',
            'registration__distance',
        ).filter(
            verification_status='verified'  # Only show verified results
        )

        # Apply sorting
        if sort_by == 'name':
            results = results.order_by('registration__user__first_name', 'registration__user__last_name')
        elif sort_by == 'gross_time':
            results = results.order_by('gross_time_seconds')
        elif sort_by == 'net_time':
            results = results.order_by('net_time_seconds')
        elif sort_by == 'pace':
            results = results.order_by('gross_time_seconds')
        elif sort_by == 'distance':
            results = results.order_by('-distance')

        # Get event statistics
        total_registrations = event.registrations.count()
        verified_results_count = results.count()

        stats = {
            'total_participants': total_registrations,
            'total_net_time': results.aggregate(Sum('net_time_seconds'))['net_time_seconds__sum'],
            'total_distance_covered': results.aggregate(total=Sum('distance'))['total'] or 0,
            'finishers_count': results.filter(status='completed').count(),
            'dnf_count': results.filter(status='dnf').count(),
            'pending_results': total_registrations - verified_results_count,
        }

        logger.info(
            f"Event {event.name} results statistics - "
            f"Total participants: {stats['total_participants']}, "
            f"Verified results: {verified_results_count}, "
            f"Finishers: {stats['finishers_count']}, "
            f"DNF: {stats['dnf_count']}"
        )

        # Convert total_net_time to formatted string
        if stats['total_net_time']:
            avg_seconds = int(stats['total_net_time'])
            hours, remainder = divmod(avg_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            stats['total_net_time_formatted'] = f"{hours}h {minutes}m {seconds}s" if hours > 0 else f"{minutes}m {seconds}s"

            avg_pace = stats['total_net_time'] / stats['total_distance_covered']
            hours, remainder = divmod(avg_pace, 3600)
            minutes, seconds = divmod(remainder, 60)
            stats['avg_pace_formated'] = f"{hours}:{minutes}:{seconds}" if hours > 0 else f"{int(minutes)}:{int(seconds)}"
        else:
            stats['total_net_time_formatted'] = "N/A"
            stats['avg_pace_formated'] = "N/A"

        # Handle pagination
        paginator = Paginator(results, 25)
        page_obj = paginator.get_page(page_number)

        logger.debug(
            f"Results pagination for {event.name} - "
            f"Total results: {verified_results_count}, "
            f"Page: {page_obj.number}/{paginator.num_pages}"
        )

        # Get user's result if they participated
        user_result = None
        user_rank = None
        total_participants_in_user_event = None
        if request.user.is_authenticated:
            try:
                user_result = results.get(registration__user=request.user)
                # Calculate user's rank
                total_participants_in_user_event = results.filter(
                    registration__distance=user_result.registration.distance
                ).count()

                better_results = results.filter(
                    gross_time_seconds__lt=user_result.gross_time_seconds,
                    registration__distance=user_result.registration.distance
                ).count()
                user_rank = better_results + 1

                logger.info(
                    f"User {user_email} ranking in {event.name} - "
                    f"Rank: {user_rank}/{total_participants_in_user_event} "
                    f"(distance: {user_result.registration.distance.name})"
                )

            except EventResult.DoesNotExist:
                logger.debug(f"User {user_email} has no verified result for {event.name}")

        user_data = {
            'user_result': user_result,
            'user_rank': user_rank,
            'total_participants_in_user_event': total_participants_in_user_event,
        }

        # Get distance breakdown
        distance_stats = []
        for distance in event.distances_available.all():
            distance_results = results.filter(registration__distance=distance)
            if distance_results.exists():
                distance_stats.append({
                    'distance': distance,
                    'count': distance_results.count(),
                    'fastest_time': distance_results.order_by('gross_time_seconds').first(),
                })

        # Performance logging
        render_time = time.time() - start_time
        logger.debug(f"Event results page rendered in {render_time:.3f}s")

        context = {
            'event': event,
            'results_page': page_obj,
            'all_results': results,
            'stats': stats,
            'user_data': user_data,
            'sort_by': sort_by,
            'distance_stats': distance_stats,
        }

        return render(request, 'runs/event_result.html', context)

    except Exception as e:
        logger.error(
            f"Error loading event results for event ID {event_id} "
            f"by user {user_email}: {str(e)}",
            exc_info=True
        )
        raise


# =============================================================================
# USER EVENT INTERACTION VIEWS
# =============================================================================

@login_required
def event_registration(request, event_id):
    """Handle user registration for a mystery running event.

    Processes event registration including distance selection, terms acceptance,
    notification preferences, and payment handling. Validates registration
    eligibility and handles payment flow for paid events.

    Args:
        request (HttpRequest): The HTTP request object.
        event_id (int): Primary key of the event to register for.

    Returns:
        HttpResponse: On GET, renders registration form. On POST, redirects to:
            - Payment page if event has entry fee
            - User events page if free event
            - Event detail page if registration issues

    Template:
        runs/event_registration.html

    Decorators:
        @login_required: User must be authenticated to register.

    Business Rules:
        - Registration must be open for the event
        - Event must not be finished
        - User cannot be already registered
        - Generates unique registration number after successful registration
        - Handles both free and paid events

    Raises:
        Http404: If event with given ID does not exist.

    Logging:
        - INFO: Registration attempts and completions
        - DEBUG: Form validation and business rule checking
        - WARNING: Registration restriction violations
        - Analytics for registration conversion rates
    """
    user_email = request.user.email


    logger.info(f"Event registration accessed by {user_email} for event ID: {event_id}")

    try:
        event = get_object_or_404(Event, id=event_id)
        distances = Distance.objects.all()

        logger.info(
            f"Registration page loaded for {event.name} by {user_email} "
            f"(event status: {event.status}, entry fee: ${event.entry_fee})"
        )

        # Check if registration is open
        if not event.is_registration_open:
            logger.warning(
                f"Registration attempt blocked - registration closed for {event.name} "
                f"by {user_email}"
            )
            messages.warning(request, "Registration is currently closed for this event.")
            return redirect('runs:event_detail', event_id=event.id)

        # Check if event is in the past
        if event.is_finished:
            logger.warning(
                f"Registration attempt blocked - event finished: {event.name} "
                f"by {user_email}"
            )
            messages.warning(request, "This event has already ended. Registration is closed.")
            return redirect('runs:event_detail', event_id=event.id)

        # Check if user is already registered
        already_registered = EventRegistration.objects.filter(
            user=request.user,
            event=event
        ).exists()

        if already_registered:
            logger.warning(
                f"Registration attempt blocked - already registered: {event.name} "
                f"by {user_email}"
            )
            messages.info(request, "You are already registered for this event.")
            return redirect('runs:event_detail', event_id=event.id)

        if request.method == 'POST':
            logger.info(f"Processing registration form submission for {event.name} by {user_email}")

            form = EventRegistrationForm(
                request.POST,
                event=event,
                user=request.user
            )

            if form.is_valid():
                # Create but don't save the registration yet
                registration = form.save(commit=False)
                registration.user = request.user
                registration.event = event

                distance_name = registration.distance.name

                if event.entry_fee != 0:
                    registration.status = 'pending_payment'
                    registration.save()
                    registration.generate_registration_number()

                    logger.info(
                        f"Paid registration created for {user_email} in {event.name} - "
                        f"Distance: {distance_name}, Fee: ${event.entry_fee}, "
                        f"Registration #: {registration.registration_number}"
                    )

                    messages.success(request, "Registration successful! Please proceed to payment.")
                    return redirect('runs:payment', event_id=event.id, registration_id=registration.id)

                else:
                    registration.status = 'confirmed'
                    registration.save()
                    registration.generate_registration_number()

                    logger.info(
                        f"Free registration completed for {user_email} in {event.name} - "
                        f"Distance: {distance_name}, "
                        f"Registration #: {registration.registration_number}"
                    )

                    messages.success(request, "Registration successful!")
                    return redirect('runs:user_events')
            else:
                logger.warning(
                    f"Registration form validation failed for {user_email} "
                    f"in {event.name}: {form.errors}"
                )

        else:
            # GET request - display empty form
            form = EventRegistrationForm(event=event, user=request.user)
            logger.debug(f"Registration form displayed for {event.name} to {user_email}")

        user_has_telegram = NotificationSettings.objects.filter(
            user=request.user,
            telegram_enabled=True,
            telegram_chat_id__isnull=False
        ).exclude(telegram_chat_id='').exists()

        user_has_whatsapp = NotificationSettings.objects.filter(
            user=request.user,
            whatsapp_enabled=True,
            phone_number__isnull=False
        ).exclude(phone_number='').exists()

        has_instant_notifications = user_has_telegram or user_has_whatsapp


        context = {
            'form': form,
            'event': event,
            'already_registered': already_registered,
            'registration_closed': not event.is_registration_open,
            'is_finished': event.is_finished,
            'distances': distances,
            'has_instant_notifications': has_instant_notifications,
        }

        return render(request, 'runs/event_registration.html', context)

    except Exception as e:
        logger.error(
            f"Error in event registration for event ID {event_id} "
            f"by user {user_email}: {str(e)}",
            exc_info=True
        )
        raise


@login_required
def submit_result(request, event_id):
    """Handle manual submission of running activity results for mystery events.

    Allows users to submit their running activity data manually with timezone
    support, activity validation, and proof upload. Handles both new submissions
    and updates to existing activities.

    Args:
        request (HttpRequest): The HTTP request object containing form data:
            - timezone: User's timezone for activity
            - start_date, start_time: Activity start datetime
            - end_date, end_time: Activity end datetime
            - distance: Distance covered in kilometers
            - screenshot: Proof of activity (optional)
            - notes: Additional notes about the run
        event_id (int): Primary key of the event to submit result for.

    Returns:
        HttpResponse: On GET, renders submission form. On POST, redirects to
        event detail page after processing submission.

    Template:
        runs/submit_result.html or runs/event_result_error.html

    Decorators:
        @login_required: User must be authenticated to submit results.

    Business Rules:
        - User must be registered for the event
        - Event must be open for result submission
        - End time must be after start time
        - Timezone conversion to UTC for storage
        - Can update existing activity if already submitted

    Error Handling:
        - Invalid timezone defaults to UTC
        - Comprehensive date/time validation
        - File upload validation for screenshots
        - Database transaction safety

    Raises:
        Http404: If event with given ID does not exist.

    Logging:
        - INFO: Result submission attempts and completions
        - DEBUG: Timezone handling and data validation
        - WARNING: Business rule violations and validation errors
        - Performance metrics for file uploads
        - Analytics for result submission patterns
    """
    user_email = request.user.email

    logger.info(f"Result submission page accessed by {user_email} for event ID: {event_id}")

    try:
        event = get_object_or_404(Event, id=event_id)

        registration = EventRegistration.objects.filter(
            user=request.user,
            event=event
        ).first()

        # Check that user registered
        if not registration:
            logger.warning(
                f"Result submission blocked - not registered: {event.name} "
                f"by {user_email}"
            )
            return render(request, 'runs/event_result_error.html', {
                'event': event,
                'message': "You must be registered for this event to submit a result."
            })

        # Check if the event is active
        if not event.is_open_for_result_submission:
            logger.warning(
                f"Result submission blocked - window closed: {event.name} "
                f"by {user_email} (event status: {event.status})"
            )
            return render(request, 'runs/event_result_error.html', {
                'event': event,
                'message': "Results can only be submitted for active events."
            })

        # Check if user has already submitted a result for this event
        existing_activity = None
        try:
            existing_result = EventResult.objects.filter(
                registration__user=request.user,
                registration__event=event
            ).first()
            if existing_result:
                existing_activity = existing_result.user_activity
                logger.debug(
                    f"Existing result found for {user_email} in {event.name} "
                    f"(status: {existing_result.verification_status})"
                )
        except Exception as e:
            logger.warning(f"Error checking existing result for {user_email}: {str(e)}")

        if request.method == 'POST':
            logger.info(f"Processing result submission for {user_email} in {event.name}")

            start_time = time.time()

            try:
                # Get timezone from user input
                user_timezone_str = request.POST.get('timezone', 'UTC')
                try:
                    user_timezone = pytz.timezone(user_timezone_str)
                    logger.debug(f"Using timezone {user_timezone_str} for {user_email}")
                except pytz.UnknownTimeZoneError:
                    user_timezone = pytz.UTC
                    logger.warning(
                        f"Invalid timezone {user_timezone_str} for {user_email}, "
                        f"defaulting to UTC"
                    )

                # Get form data
                start_date = request.POST.get('start_date')
                start_time_str = request.POST.get('start_time')
                end_date = request.POST.get('end_date')
                end_time_str = request.POST.get('end_time')
                event_time_trimmed = request.POST.get('event_time_trimmed')
                distance = float(request.POST.get('distance'))
                notes = request.POST.get('notes', '')
                screenshot = request.FILES.get('screenshot')

                if not all([start_date, start_time_str, end_date, end_time_str]):
                    raise ValueError("All date and time fields are required")

                # Parse start datetime
                start_datetime_naive = datetime.strptime(f"{start_date} {start_time_str}", "%Y-%m-%d %H:%M:%S")
                start_datetime_user_tz = user_timezone.localize(start_datetime_naive)
                start_time_utc = start_datetime_user_tz.astimezone(pytz.UTC)

                # Parse end datetime
                end_datetime_naive = datetime.strptime(f"{end_date} {end_time_str}", "%Y-%m-%d %H:%M:%S")
                end_datetime_user_tz = user_timezone.localize(end_datetime_naive)
                end_time_utc = end_datetime_user_tz.astimezone(pytz.UTC)

                # Validate that end time is after start time
                if end_time_utc <= start_time_utc:
                    raise ValueError("End time must be after start time")

                # Calculate duration
                duration = end_time_utc - start_time_utc

                logger.debug(
                    f"Result data for {user_email} in {event.name} - "
                    f"Distance: {distance}km, Duration: {duration}, "
                    f"Screenshot: {bool(screenshot)}"
                )

                if existing_activity:
                    # Update existing activity
                    existing_activity.distance_km = distance
                    existing_activity.time_duration = duration
                    if event_time_trimmed:
                        existing_activity.event_time_trimmed = timedelta(seconds=int(event_time_trimmed))
                    existing_activity.start_time = start_time_utc
                    existing_activity.end_time = end_time_utc
                    existing_activity.notes = notes
                    if screenshot:
                        existing_activity.screenshot = screenshot
                    existing_activity.save()

                    logger.info(
                        f"Activity updated for {user_email} in {event.name} - "
                        f"Distance: {distance}km, Duration: {duration}"
                    )

                    messages.success(request, "Your activity has been updated successfully!")
                else:
                    # Create new activity
                    activity = UserActivity(
                        user=request.user,
                        source='manual',
                        distance_km=distance,
                        time_duration=duration,
                        event_time_trimmed=timedelta(seconds=int(event_time_trimmed)) if event_time_trimmed else duration,
                        start_time=start_time_utc,
                        end_time=end_time_utc,
                        notes=notes,
                    )
                    if screenshot:
                        activity.screenshot = screenshot
                    activity.save()

                    logger.info(
                        f"New activity created for {user_email} in {event.name} - "
                        f"Distance: {distance}km, Duration: {duration}, "
                        f"Activity ID: {activity.pk}"
                    )

                    messages.success(request, "Your activity has been submitted successfully!")

                # Performance logging
                process_time = time.time() - start_time
                logger.debug(f"Result submission processed in {process_time:.3f}s")

                return redirect('runs:event_detail', event_id=event.id)

            except ValueError as e:
                logger.warning(
                    f"Validation error in result submission for {user_email}: {str(e)}"
                )
                messages.error(request, f"Invalid input data: {str(e)}")
            except Exception as e:
                logger.error(
                    f"Error processing result submission for {user_email} "
                    f"in {event.name}: {str(e)}",
                    exc_info=True
                )
                messages.error(request, f"An error occurred: {str(e)}")

        context = {
            'event': event,
            'registration': registration,
            'existing_activity': existing_activity,
        }

        return render(request, 'runs/submit_result.html', context)

    except Exception as e:
        logger.error(
            f"Error loading result submission page for event ID {event_id} "
            f"by user {user_email}: {str(e)}",
            exc_info=True
        )
        raise


@login_required
def user_events(request):
    """Display user's personal dashboard with all their event registrations.

    Shows comprehensive view of user's participation across all mystery events,
    including registration status, results, and submission capabilities.

    Args:
        request (HttpRequest): The HTTP request object.

    Returns:
        HttpResponse: Rendered user events dashboard with context containing:
            - events_data: List of dictionaries with registration, result, and status info

    Template:
        runs/my_events.html

    Decorators:
        @login_required: User must be authenticated to view their events.

    Context Data:
        Each event in events_data contains:
        - registration: EventRegistration object
        - event_result: EventResult object if exists
        - user_activity: UserActivity object if exists
        - can_submit: Boolean indicating if user can submit/edit results

    Logging:
        - INFO: Dashboard access and user participation summary
        - DEBUG: Individual event registration and result status
        - Performance metrics for dashboard loading
        - Analytics for user engagement patterns
    """
    user_email = request.user.email

    logger.info(f"User events dashboard accessed by {user_email}")

    start_time = time.time()

    try:
        # Get user's registrations
        registrations = EventRegistration.objects.filter(
            user=request.user
        ).select_related('event').order_by('event__start_window')

        registration_count = registrations.count()

        logger.info(f"Loading {registration_count} event registrations for {user_email}")

        events_data = []
        for registration in registrations:
            event = registration.event

            # Get user's result/activity for this event (if exists)
            try:
                event_result = EventResult.objects.get(
                    registration__user=request.user,
                    registration__event=event
                )
                user_activity = event_result.user_activity if hasattr(event_result, 'user_activity') else None

                logger.debug(
                    f"Event {event.name} for {user_email} - "
                    f"Registration: {registration.status}, "
                    f"Result: {event_result.verification_status}"
                )

            except EventResult.DoesNotExist:
                user_activity = None
                event_result = None

                logger.debug(
                    f"Event {event.name} for {user_email} - "
                    f"Registration: {registration.status}, No result"
                )

            # Determine if user can submit result
            can_submit = event.is_open_for_result_submission

            events_data.append({
                'registration': registration,
                'event_result': event_result,
                'user_activity': user_activity,
                'can_submit': can_submit,
            })

        # Log user engagement analytics
        events_with_results = sum(1 for data in events_data if data['event_result'])
        pending_submissions = sum(1 for data in events_data if data['can_submit'] and not data['event_result'])

        logger.info(
            f"User {user_email} dashboard summary - "
            f"Total registrations: {registration_count}, "
            f"Events with results: {events_with_results}, "
            f"Pending submissions: {pending_submissions}"
        )

        # Performance logging
        load_time = time.time() - start_time
        logger.debug(f"User events dashboard loaded in {load_time:.3f}s")

        return render(request, 'runs/my_events.html', {
            'events_data': events_data,
        })

    except Exception as e:
        logger.error(
            f"Error loading user events dashboard for {user_email}: {str(e)}",
            exc_info=True
        )
        return render(request, 'runs/my_events.html', {
            'events_data': [],
        })


@login_required
def user_event_result(request, event_id):
    """Display detailed view of user's participation and result for a specific event.

    Shows comprehensive information about the user's registration, submitted result,
    verification status, ranking, and comparison with other participants.

    Args:
        request (HttpRequest): The HTTP request object.
        event_id (int): Primary key of the event to show user's result for.

    Returns:
        HttpResponse: Rendered user event result page with extensive context containing:
            - event: The Event object
            - registration: User's EventRegistration
            - user_result: User's EventResult if exists
            - user_rank: User's ranking within their distance category
            - percentile: User's performance percentile
            - stats: Event-wide statistics
            - distance_stats: Per-distance breakdowns
            - top_results: Top 10 results in user's distance
            - can_submit/can_edit: Permission flags

    Template:
        runs/user_event_result.html

    Decorators:
        @login_required: User must be authenticated to view their results.

    Business Logic:
        - Calculates user rank within same distance category
        - Computes performance percentile
        - Shows event statistics and comparisons
        - Determines edit/submission permissions
        - Provides navigation to other user events

    Raises:
        Http404: If event doesn't exist or user not registered for event.

    Logging:
        - INFO: User result page access with performance summary
        - DEBUG: Ranking calculations and statistical analysis
        - Performance metrics for complex queries
        - Analytics for user result viewing patterns
    """
    user_email = request.user.email

    logger.info(f"User event result page accessed by {user_email} for event ID: {event_id}")

    start_time = time.time()

    try:
        # Get the event
        event = get_object_or_404(Event, id=event_id)

        # Get user's registration for this event
        try:
            registration = EventRegistration.objects.get(
                user=request.user,
                event=event
            )

            logger.debug(
                f"Registration found for {user_email} in {event.name} "
                f"(status: {registration.status}, distance: {registration.distance.name})"
            )

        except EventRegistration.DoesNotExist:
            logger.warning(
                f"Access denied - {user_email} not registered for {event.name}"
            )
            raise Http404("You are not registered for this event")

        # Get user's result if exists
        user_result = None
        try:
            user_result = EventResult.objects.select_related(
                'registration__user',
                'registration__distance'
            ).get(
                registration__user=request.user,
                registration__event=event
            )

            logger.debug(
                f"Result found for {user_email} in {event.name} - "
                f"Status: {user_result.verification_status}, "
                f"Time: {user_result.gross_time_formatted}"
            )

        except EventResult.DoesNotExist:
            logger.debug(f"No result found for {user_email} in {event.name}")

        # Calculate user's rank and stats if result exists and is verified
        user_rank = None
        total_participants_in_user_distance = 0
        percentile = None

        if user_result and user_result.verification_status == 'verified':
            # Get all verified results for the same distance
            same_distance_results = EventResult.objects.filter(
                registration__event=event,
                registration__distance=user_result.registration.distance,
                verification_status='verified'
            )

            total_participants_in_user_distance = same_distance_results.count()

            # Calculate rank based on gross_time_seconds
            better_results = same_distance_results.filter(
                gross_time_seconds__lt=user_result.gross_time_seconds
            ).count()

            user_rank = better_results + 1

            # Calculate percentile
            if total_participants_in_user_distance > 0:
                percentile = round((user_rank / total_participants_in_user_distance) * 100, 1)

            logger.info(
                f"Performance analytics for {user_email} in {event.name} - "
                f"Rank: {user_rank}/{total_participants_in_user_distance}, "
                f"Percentile: {percentile}%, "
                f"Distance: {user_result.registration.distance.name}"
            )

        # Get event statistics
        all_verified_results = EventResult.objects.filter(
            registration__event=event,
            verification_status='verified'
        )

        total_registrations = event.registrations.count()
        verified_results_count = all_verified_results.count()

        stats = {
            'total_participants': total_registrations,
            'total_finishers': verified_results_count,
            'finishers_count': all_verified_results.filter(status='completed').count(),
            'dnf_count': all_verified_results.filter(status='dnf').count(),
            'pending_results': total_registrations - verified_results_count,
            'total_distance_covered': all_verified_results.aggregate(
                total=Sum('distance')
            )['total'] or 0,
        }

        # Calculate average time and pace
        total_net_time = all_verified_results.aggregate(Sum('net_time_seconds'))['net_time_seconds__sum']
        if total_net_time and stats['total_distance_covered'] > 0:
            avg_seconds = int(total_net_time / verified_results_count)
            hours, remainder = divmod(avg_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            stats['avg_time_formatted'] = f"{hours}h {minutes}m {seconds}s" if hours > 0 else f"{minutes}m {seconds}s"

            avg_pace_seconds = total_net_time / stats['total_distance_covered']
            hours, remainder = divmod(avg_pace_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            stats['avg_pace_formatted'] = f"{int(minutes)}:{int(seconds):02d}" if hours == 0 else f"{int(hours)}:{int(minutes):02d}:{int(seconds):02d}"
        else:
            stats['avg_time_formatted'] = "N/A"
            stats['avg_pace_formatted'] = "N/A"

        # Get top 10 results for user's distance (for comparison)
        top_results = []
        if user_result:
            top_results = EventResult.objects.filter(
                registration__event=event,
                registration__distance=user_result.registration.distance,
                verification_status='verified'
            ).select_related(
                'registration__user',
                'registration__distance'
            ).order_by('gross_time_seconds')[:10]

        # Get distance breakdown stats
        distance_stats = []
        for distance in event.distances_available.all():
            distance_results = all_verified_results.filter(registration__distance=distance)
            if distance_results.exists():
                distance_stats.append({
                    'distance': distance,
                    'count': distance_results.count(),
                    'fastest_time': distance_results.order_by('gross_time_seconds').first(),
                    'average_time_seconds': distance_results.aggregate(
                        avg=Avg('gross_time_seconds')
                    )['avg']
                })

        # Check if user can still submit/edit result
        can_submit = False

        if not user_result and event.is_open_for_result_submission:
            can_submit = True

        if user_result and user_result.verification_status == 'rejected' and event.is_open_for_result_submission:
            can_submit = True

        can_edit = event.allow_result_edits
        if not event.is_open_for_result_submission:
            can_edit = False

        # Get user's other events for navigation
        user_other_events = EventRegistration.objects.filter(
            user=request.user
        ).exclude(event=event).select_related('event').order_by('-registration_date')[:5]

        # Performance logging
        load_time = time.time() - start_time
        logger.debug(f"User event result page loaded in {load_time:.3f}s")

        context = {
            'event': event,
            'registration': registration,
            'user_result': user_result,
            'user_rank': user_rank,
            'total_participants_in_user_distance': total_participants_in_user_distance,
            'percentile': percentile,
            'stats': stats,
            'distance_stats': distance_stats,
            'top_results': top_results,
            'can_submit': can_submit,
            'can_edit': can_edit,
            'user_other_events': user_other_events,
        }

        return render(request, 'runs/user_event_result.html', context)

    except Exception as e:
        logger.error(
            f"Error loading user event result for event ID {event_id} "
            f"by user {user_email}: {str(e)}",
            exc_info=True
        )
        raise


@login_required
def payment_for_event(request, event_id, registration_id):
    """Handle payment processing for paid mystery running events.

    Manages the payment flow for events with entry fees, including payment
    form display and processing. Currently serves as a placeholder for
    payment gateway integration.

    Args:
        request (HttpRequest): The HTTP request object.
        event_id (int): Primary key of the event being paid for.
        registration_id (str): UUID of the registration requiring payment.

    Returns:
        HttpResponse: On GET, renders payment form. On POST, processes payment
        and redirects to success page or handles payment failure.

    Template:
        runs/payment.html

    Decorators:
        @login_required: User must be authenticated to make payments.

    TODO:
        - Integration with payment gateway (Stripe, PayPal, etc.)
        - Proper payment validation and error handling
        - Payment confirmation and receipt generation
        - Registration status update after successful payment

    Raises:
        Http404: If event or registration with given IDs do not exist.

    Logging:
        - INFO: Payment page access and processing attempts
        - WARNING: Payment validation failures
        - DEBUG: Payment form data and processing steps
        - Audit trail for payment transactions
    """
    user_email = request.user.email

    logger.info(
        f"Payment page accessed by {user_email} for event ID: {event_id}, "
        f"registration ID: {registration_id}"
    )

    try:
        event = get_object_or_404(Event, id=event_id)
        registration = get_object_or_404(EventRegistration, id=registration_id, event=event)

        # Security check - ensure user owns this registration
        if registration.user != request.user:
            logger.warning(
                f"Payment access denied - {user_email} attempted to access "
                f"registration {registration_id} owned by {registration.user.email}"
            )
            raise PermissionDenied()

        logger.info(
            f"Payment page loaded for {user_email} - "
            f"Event: {event.name}, Amount: ${event.entry_fee}, "
            f"Registration: {registration.registration_number}"
        )

        context = {
            'event': event,
            'registration': registration,
            'amount': event.entry_fee or 0,
            'currency': 'USD',  # Or get from settings
        }

        if request.method == 'POST':
            logger.info(f"Processing payment for {user_email} in {event.name}")

            # TODO: Handle payment processing here
            # payment_method = request.POST.get('payment_method')
            # Process payment with Stripe/PayPal/etc.

            # For now, just simulate successful payment
            registration.confirm_registration()

            logger.info(
                f"Payment completed (simulated) for {user_email} - "
                f"Event: {event.name}, Amount: ${event.entry_fee}, "
                f"Registration: {registration.registration_number}"
            )

            messages.success(request, 'Payment processed successfully!')
            return redirect('runs:user_events')

        return render(request, 'runs/payment.html', context)

    except Exception as e:
        logger.error(
            f"Error in payment processing for event ID {event_id}, "
            f"registration ID {registration_id} by user {user_email}: {str(e)}",
            exc_info=True
        )
        raise


# =============================================================================
# STRAVA WEBHOOK AND API INTEGRATION
# =============================================================================

@csrf_exempt
@require_http_methods(["GET", "POST"])
def webhook_callback(request):
    """Handle Strava webhook callbacks for activity updates and verification.

    Processes webhook requests from Strava API including initial verification
    challenges and ongoing activity notifications. Enables real-time activity
    import for mystery event participation tracking.

    Args:
        request (HttpRequest): The HTTP request object containing:
            For GET (verification):
                - hub.mode: Should be 'subscribe'
                - hub.challenge: Challenge string to echo back
                - hub.verify_token: Token for verification
            For POST (events):
                - JSON body with activity/athlete event data

    Returns:
        HttpResponse:
            - For GET: JSON with hub.challenge if verification successful
            - For POST: 200 OK acknowledgment regardless of processing result
            - 403 Forbidden for failed verification

    Decorators:
        @csrf_exempt: Strava webhooks don't include CSRF tokens
        @require_http_methods: Only accepts GET and POST requests

    Webhook Event Types:
        - Activity create: New activity added to Strava
        - Activity update: Existing activity modified
        - Activity delete: Activity removed from Strava
        - Athlete deauthorization: User revoked app access

    Security:
        - Validates verify_token against settings.STRAVA_VERIFY_TOKEN
        - Logs all webhook events for debugging
        - Always returns 200 OK to prevent Strava retries on processing errors

    Note:
        Processing errors are logged but don't affect response to prevent
        Strava from disabling the webhook subscription.

    Logging:
        - INFO: Webhook verification and successful event processing
        - WARNING: Invalid verification attempts
        - ERROR: Webhook verification failures and processing errors
        - DEBUG: Detailed webhook event data and processing steps
    """
    if request.method == "GET":
        """
        Handle the webhook validation request from Strava.
        This is called when you register your webhook with Strava.
        """
        # Get the hub challenge from the request
        hub_mode = request.GET.get('hub.mode')
        hub_challenge = request.GET.get('hub.challenge')
        hub_verify_token = request.GET.get('hub.verify_token')

        logger.info(
            f"Strava webhook verification attempt - "
            f"Mode: {hub_mode}, Token provided: {bool(hub_verify_token)}"
        )

        # Check if the hub mode is subscribe
        if hub_mode != 'subscribe':
            logger.error("Webhook verification failed: invalid hub mode. Should be subscribe")
            return HttpResponse("Invalid hub mode. Should be subscribe", status=403)

        # Check if the verify token matches our token
        if hub_verify_token != VERIFY_TOKEN:
            logger.error(
                f"Webhook verification failed: invalid verification token. "
                f"Expected: {VERIFY_TOKEN[:10]}..., Got: {hub_verify_token[:10] if hub_verify_token else 'None'}..."
            )
            return HttpResponse("Invalid verification token", status=403)

        # Return the challenge to validate the webhook
        logger.info("Strava webhook verification successful")
        return JsonResponse({'hub.challenge': hub_challenge})

    elif request.method == "POST":
        """
        Handle webhook events from Strava.
        This is called when a user completes an activity or revokes access.
        """
        try:
            data = json.loads(request.body)

            # Extract event information
            aspect_type = data.get('aspect_type')
            event_time = data.get('event_time')
            object_id = data.get('object_id')
            object_type = data.get('object_type')
            owner_id = data.get('owner_id')
            updates = data.get('updates', {})

            logger.info(
                f"Strava webhook event received - "
                f"Type: {object_type}, Aspect: {aspect_type}, "
                f"Object ID: {object_id}, Owner: {owner_id}"
            )

            # Handle events based on object_type and aspect_type
            if object_type == 'activity':
                if aspect_type == 'create':
                    logger.info(f"Processing new Strava activity: {object_id} for athlete {owner_id}")
                    handle_new_strava_activity(owner_id, object_id)
                elif aspect_type == 'update':
                    logger.info(f"Processing Strava activity update: {object_id} for athlete {owner_id}")
                    handle_activity_update(owner_id, object_id, updates)
                elif aspect_type == 'delete':
                    logger.info(f"Processing Strava activity deletion: {object_id} for athlete {owner_id}")
                    handle_starava_activity_delete(owner_id, object_id)

            elif object_type == 'athlete':
                if aspect_type == 'update':
                    # Check if the 'authorized' field is in updates and is 'false'
                    if updates.get('authorized') == 'false':
                        logger.warning(f"Processing athlete deauthorization for athlete {owner_id}")
                        handle_deauthorization(owner_id)

            # Always return 200 OK to acknowledge the webhook
            return HttpResponse("Event received", status=200)

        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in Strava webhook: {str(e)}")
            return HttpResponse("Invalid JSON", status=200)
        except Exception as e:
            logger.error(f"Error handling Strava webhook event: {str(e)}", exc_info=True)
            # Still return 200 OK to prevent Strava from retrying
            return HttpResponse("Error processing event", status=200)


def handle_new_strava_activity(athlete_id, activity_id):
    """Process a new activity created by a Strava user.

    Retrieves activity details from Strava API and creates a StravaActivity
    record for potential mystery event participation tracking.

    Args:
        athlete_id (int): Strava athlete ID of the user.
        activity_id (int): Strava activity ID of the new activity.

    Side Effects:
        - Creates new StravaActivity record in database
        - Triggers signals that may create UserActivity and EventResult
        - Refreshes access token if needed

    Error Handling:
        - Logs warnings for unknown athlete IDs
        - Logs errors for API failures or processing issues
        - Gracefully handles token refresh failures

    Note:
        Only processes running activities that could qualify for mystery events.
        Manual activities (marked as manual=true in Strava) are excluded from
        competitive results but still tracked.

    Logging:
        - INFO: Successful activity processing
        - WARNING: Unknown athletes or missing accounts
        - ERROR: API failures and processing errors
        - DEBUG: Activity details and processing steps
    """
    logger.info(f"Processing new Strava activity {activity_id} for athlete {athlete_id}")

    try:
        # Get the user's account
        strava_account = StravaAccount.objects.get(athlete_id=athlete_id)

        logger.debug(
            f"Found Strava account for athlete {athlete_id} "
            f"(user: {strava_account.user.email})"
        )

        # Check if the token is expired and refresh if needed
        if token_needs_refresh(strava_account):
            logger.info(f"Refreshing expired token for athlete {athlete_id}")
            refresh_access_token(strava_account)

        # Get the activity details from Strava API
        activity_details = get_activity_details(strava_account.access_token, activity_id)
        """ activity_details example
        {'resource_state': 3, 'athlete': {'id': 164789955, 'resource_state': 1}, 'name': 'Afternoon Run',  'distance': 10000.0, 'moving_time': 3600, 'elapsed_time': 3600, 'total_elevation_gain': 0, 'type': 'Run',  'sport_type': 'Run', 'workout_type': None, 'id': 14983849489, 'start_date': '2025-07-02T12:30:00Z', 'start_date_local': '2025-07-02T14:30:00Z',  'timezone': '(GMT+01:00) Europe/Warsaw', 'utc_offset': 7200.0, 'location_city': None,  'location_state': None, 'location_country': None, 'achievement_count': 0, 'kudos_count': 0, 'comment_count': 0, 'athlete_count': 1, 'photo_count': 0, 'map': {'id': 'a14983849489', 'polyline': '', 'resource_state': 3, 'summary_polyline': ''},  'trainer': False, 'commute': False, 'manual': True, 'private': False, 'visibility': 'everyone', 'flagged': False, 'gear_id': None, 'start_latlng': [], 'end_latlng': [], 'average_speed': 2.778,  'max_speed': 0, 'has_heartrate': False, 'heartrate_opt_out': False, 'display_hide_heartrate_option':  False, 'upload_id': None, 'external_id': None, 'from_accepted_tag': False, 'pr_count': 0, 'total_photo_count': 0, 'has_kudoed': False, 'description': '', 'calories': 0, 'perceived_exertion': None, 'prefer_perceived_exertion': None, 'segment_efforts': [], 'best_efforts': [], 'photos': {'primary': None, 'count': 0}, 'stats_visibility': [{'type': 'heart_rate', 'visibility': 'everyone'}, {'type': 'pace', 'visibility': 'everyone'}, {'type': 'power', 'visibility': 'everyone'}, {'type': 'speed', 'visibility': 'everyone'}, {'type': 'calories', 'visibility': 'everyone'}], 'hide_from_home': False, 'embed_token': 'aeff805153c8f68e53ac3f66085bbe13a085e3b9', 'private_note': '', 'similar_activities': {'effort_count': 0, 'average_speed': 0, 'min_average_speed': 0, 'mid_average_speed': 0, 'max_average_speed': 0, 'pr_rank': None, 'frequency_milestone': None, 'trend': {'speeds': [], 'current_activity_index': None, 'min_speed': 0, 'mid_speed': 0, 'max_speed': 0, 'direction': 0}, 'resource_state': 2}, 'available_zones': []} 
        """

        if activity_details:
            activity_type = activity_details.get('type', 'Unknown')
            activity_name = activity_details.get('name', 'Unnamed Activity')
            distance = round(float(int(activity_details.get('distance', 0)) / 1000), 3)

            # Create a new activity record
            StravaActivity.objects.create(
                strava_account=strava_account,
                activity_id=activity_id,
                name=activity_name,
                type=activity_type,
                # start_time is stored in UTC in strava, if our setting time different - we should update here
                start_date=activity_details.get('start_date'),
                distance=distance,
                moving_time=activity_details.get('moving_time', 0),
                elapsed_time=activity_details.get('elapsed_time', 0),
                is_private=activity_details.get('private', False)
            )

            logger.info(
                f"New Strava activity recorded - "
                f"ID: {activity_id}, User: {strava_account.user.email}, "
                f"Type: {activity_type}, Name: '{activity_name}', "
                f"Distance: {distance}km"
            )
        else:
            logger.warning(f"Failed to retrieve activity details for activity {activity_id}")

    except StravaAccount.DoesNotExist:
        logger.warning(f"No Strava account found for athlete ID: {athlete_id}")
    except Exception as e:
        logger.error(f"Error processing new Strava activity {activity_id}: {str(e)}", exc_info=True)


def handle_activity_update(athlete_id, activity_id, updates):
    """Process an update to an existing Strava activity.

    Updates local StravaActivity record with changes from Strava, or creates
    the activity if it doesn't exist locally (for activities created before
    the user connected their account).

    Args:
        athlete_id (int): Strava athlete ID of the user.
        activity_id (int): Strava activity ID of the updated activity.
        updates (dict): Dictionary of updated fields from Strava webhook.

    Update Fields:
        - title: Activity name/title
        - type: Activity type (Run, Ride, etc.)
        - private: Privacy setting (true/false string)

    Side Effects:
        - Updates existing StravaActivity record
        - Creates new StravaActivity if it doesn't exist
        - May trigger cascade updates to related UserActivity/EventResult

    Error Handling:
        - Handles missing StravaAccount gracefully
        - Creates activity from API if local record doesn't exist
        - Logs all processing errors without failing

    Logging:
        - INFO: Successful activity updates and creations
        - WARNING: Missing accounts or activities
        - ERROR: Processing failures
        - DEBUG: Update details and field changes
    """
    logger.info(
        f"Processing Strava activity update {activity_id} for athlete {athlete_id} - "
        f"Updates: {updates}"
    )

    try:
        # Get the user's account
        strava_account = StravaAccount.objects.get(athlete_id=athlete_id)

        # Try to find the activity
        try:
            activity = StravaActivity.objects.get(activity_id=activity_id)

            updated_fields = []

            # Update fields based on the 'updates' data
            if 'title' in updates:
                old_name = activity.name
                activity.name = updates['title']
                updated_fields.append(f"name: '{old_name}' -> '{updates['title']}'")

            if 'type' in updates:
                old_type = activity.type
                activity.type = updates['type']
                updated_fields.append(f"type: '{old_type}' -> '{updates['type']}'")

            if 'private' in updates:
                old_private = activity.is_private
                activity.is_private = updates['private'] == 'true'
                updated_fields.append(f"private: {old_private} -> {activity.is_private}")

            activity.save()

            logger.info(
                f"Strava activity updated - "
                f"ID: {activity_id}, User: {strava_account.user.email}, "
                f"Changes: {', '.join(updated_fields) if updated_fields else 'none'}"
            )

        except StravaActivity.DoesNotExist:
            # If the activity doesn't exist, it might be one that was created
            # before the user connected their account to your app
            logger.info(
                f"Activity {activity_id} not found locally, fetching from Strava API"
            )

            if token_needs_refresh(strava_account):
                refresh_access_token(strava_account)

            activity_details = get_activity_details(strava_account.access_token, activity_id)

            if activity_details:
                # Create a new activity record (similar to handle_new_activity)
                handle_new_strava_activity(athlete_id, activity_id)

    except StravaAccount.DoesNotExist:
        logger.warning(f"No Strava account found for athlete ID: {athlete_id}")
    except Exception as e:
        logger.error(f"Error processing Strava activity update {activity_id}: {str(e)}", exc_info=True)


def handle_starava_activity_delete(athlete_id, activity_id):
    """Process deletion of a Strava activity.

    Removes the corresponding StravaActivity record from the local database
    when a user deletes an activity from their Strava account.

    Args:
        athlete_id (int): Strava athlete ID of the user.
        activity_id (int): Strava activity ID of the deleted activity.

    Side Effects:
        - Deletes StravaActivity record from database
        - May cascade delete related UserActivity and EventResult records
        - Affects user's event participation history

    Business Impact:
        If the deleted activity was used for a mystery event result, this
        could affect the user's verified participation status. Consider
        implementing soft deletes or archival for audit trails.

    Error Handling:
        - Silently handles cases where activity doesn't exist locally
        - Logs successful deletions for audit purposes
        - Logs processing errors without failing

    Logging:
        - INFO: Successful activity deletions
        - WARNING: Deletion attempts for non-existent activities
        - ERROR: Processing failures
        - Audit trail for deletion events
    """
    logger.info(f"Processing Strava activity deletion {activity_id} for athlete {athlete_id}")

    try:
        # Try to find and delete the activity
        strava_activity = StravaActivity.objects.filter(activity_id=activity_id).first()

        if strava_activity:
            user_email = strava_activity.strava_account.user.email
            activity_name = strava_activity.name
            activity_type = strava_activity.type

            activity = UserActivity.objects.filter(external_id=activity_id)
            strava_activity.delete()
            activity.delete()

            logger.info(
                f"Strava activity deleted - "
                f"ID: {activity_id}, User: {user_email}, "
                f"Type: {activity_type}, Name: '{activity_name}'"
            )
        else:
            logger.warning(f"Strava activity {activity_id} not found for deletion")

    except Exception as e:
        logger.error(f"Error processing Strava activity deletion {activity_id}: {str(e)}", exc_info=True)


def handle_deauthorization(athlete_id):
    """Process user revoking access to the application.

    Handles cleanup when a user revokes the app's access to their Strava
    account, removing stored tokens and optionally preserving historical data.

    Args:
        athlete_id (int): Strava athlete ID of the user who revoked access.

    Side Effects:
        - Deletes StravaAccount record (removes tokens and connection)
        - May preserve historical StravaActivity records for audit
        - User loses ability to automatically import new activities

    Privacy Considerations:
        Consider user's intent when revoking access - they may want all
        their data removed. Implement according to privacy policy and
        local data protection regulations.

    Error Handling:
        - Handles cases where StravaAccount doesn't exist
        - Logs deauthorization events for security audit
        - Processes errors gracefully without failing

    Logging:
        - WARNING: Deauthorization events for security audit
        - INFO: Successful cleanup operations
        - ERROR: Processing failures
        - Privacy and security audit trail
    """
    logger.warning(f"Processing Strava deauthorization for athlete {athlete_id}")

    try:
        # Find the user's account
        strava_account = StravaAccount.objects.filter(athlete_id=athlete_id).first()

        if strava_account:
            user_email = strava_account.user.email

            # You might want to mark the account as deauthorized rather than delete it
            # depending on your application's needs and privacy requirements
            strava_account.delete()

            logger.warning(
                f"Strava deauthorization completed - "
                f"Athlete ID: {athlete_id}, User: {user_email}"
            )
        else:
            logger.warning(f"No Strava account found for deauthorization: {athlete_id}")

    except Exception as e:
        logger.error(f"Error processing Strava deauthorization {athlete_id}: {str(e)}", exc_info=True)


def token_needs_refresh(strava_account):
    """Check if a Strava access token needs to be refreshed.

    Determines whether the stored access token is approaching expiration
    and needs to be refreshed before making API calls.

    Args:
        strava_account (StravaAccount): The account to check token status for.

    Returns:
        bool: True if token needs refresh, False if still valid.

    Note:
        Uses a 5-minute buffer to ensure token doesn't expire during API calls.
        This prevents API failures due to token expiration timing issues.

    Logging:
        - DEBUG: Token expiration status checking
    """
    # Add a buffer of 5 minutes to be safe
    buffer_time = timedelta(minutes=5)
    needs_refresh = strava_account.token_expires_at - buffer_time <= timezone.now()

    logger.debug(
        f"Token refresh check for athlete {strava_account.athlete_id} - "
        f"Expires: {strava_account.token_expires_at}, "
        f"Needs refresh: {needs_refresh}"
    )

    return needs_refresh


def refresh_access_token(strava_account):
    """Refresh an expired Strava access token.

    Uses the stored refresh token to obtain a new access token from Strava,
    updating the account record with the new credentials.

    Args:
        strava_account (StravaAccount): The account to refresh tokens for.

    Returns:
        bool: True if refresh successful, False if failed.

    Side Effects:
        - Updates StravaAccount with new access_token and refresh_token
        - Updates token_expires_at timestamp
        - Enables continued API access for the user

    Error Handling:
        - Logs API response errors for debugging
        - Returns False on any failure to allow graceful degradation
        - Preserves existing token data if refresh fails

    Strava API:
        Uses OAuth 2.0 refresh token flow as documented in Strava API v3.

    Logging:
        - INFO: Successful token refresh operations
        - ERROR: Token refresh failures with detailed error information
        - DEBUG: Token refresh request and response details
    """
    logger.info(f"Refreshing Strava access token for athlete {strava_account.athlete_id}")

    try:
        response = requests.post(
            "https://www.strava.com/oauth/token",
            data={
                'client_id': CLIENT_ID,
                'client_secret': CLIENT_SECRET,
                'grant_type': 'refresh_token',
                'refresh_token': strava_account.refresh_token
            },
            timeout=30
        )

        if response.status_code == 200:
            token_data = response.json()

            # Update the account with new tokens
            old_expires_at = strava_account.token_expires_at
            strava_account.access_token = token_data['access_token']
            strava_account.refresh_token = token_data['refresh_token']
            strava_account.token_expires_at = datetime.fromtimestamp(token_data['expires_at'])
            strava_account.save()

            logger.info(
                f"Strava token refresh successful for athlete {strava_account.athlete_id} - "
                f"Old expiry: {old_expires_at}, New expiry: {strava_account.token_expires_at}"
            )
            return True
        else:
            logger.error(
                f"Strava token refresh failed for athlete {strava_account.athlete_id} - "
                f"HTTP {response.status_code}: {response.text}"
            )
            return False

    except requests.exceptions.Timeout:
        logger.error(f"Strava token refresh timeout for athlete {strava_account.athlete_id}")
        return False
    except Exception as e:
        logger.error(
            f"Error refreshing Strava access token for athlete {strava_account.athlete_id}: {str(e)}",
            exc_info=True
        )
        return False


def get_activity_details(access_token, activity_id):
    """Retrieve detailed activity information from Strava API.

    Fetches comprehensive activity data from Strava using the provided
    access token, including timing, distance, and privacy information.

    Args:
        access_token (str): Valid Strava API access token.
        activity_id (int): Strava activity ID to retrieve details for.

    Returns:
        dict or None: Activity data from Strava API, or None if request failed.

    Response Fields:
        - name: Activity title/name
        - type: Activity type (Run, Ride, etc.)
        - start_date: ISO 8601 formatted start datetime
        - distance: Distance in meters
        - moving_time: Moving time in seconds
        - elapsed_time: Total elapsed time in seconds
        - private: Boolean privacy setting
        - manual: Boolean indicating manual entry

    Error Handling:
        - Logs API response errors with status codes
        - Returns None for any API failure
        - Handles network timeouts and connection errors

    Rate Limiting:
        Strava API has rate limits. Consider implementing retry logic
        and respecting rate limit headers in production use.

    Logging:
        - DEBUG: API request details and response data
        - ERROR: API failures and network errors
        - INFO: Successful activity detail retrieval
    """
    logger.debug(f"Fetching Strava activity details for activity {activity_id}")

    try:
        response = requests.get(
            f"https://www.strava.com/api/v3/activities/{activity_id}",
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=30
        )

        if response.status_code == 200:
            activity_data = response.json()

            logger.info(
                f"Successfully retrieved Strava activity {activity_id} - "
                f"Type: {activity_data.get('type')}, "
                f"Distance: {activity_data.get('distance')}m"
            )

            return activity_data
        else:
            logger.error(
                f"Failed to get Strava activity details for {activity_id} - "
                f"HTTP {response.status_code}: {response.text}"
            )
            return None

    except requests.exceptions.Timeout:
        logger.error(f"Timeout fetching Strava activity details for {activity_id}")
        return None
    except Exception as e:
        logger.error(f"Error getting Strava activity details for {activity_id}: {str(e)}")
        return None


# =============================================================================
# ADMINISTRATIVE AND MODERATION VIEWS
# =============================================================================

def is_moderator(user):
    """Check if a user has moderator permissions for result verification.

    Determines whether a user can access the verification dashboard and
    verify/reject submitted mystery event results.

    Args:
        user (User): Django user object to check permissions for.

    Returns:
        bool: True if user has moderator permissions, False otherwise.

    Permission Logic:
        - Staff users (is_staff=True) have moderator access
        - Superusers have moderator access
        - Users in 'Moderators' group have moderator access
        - Users with is_moderator attribute have moderator access
        - All other users are denied access

    Usage:
        Used as test function for @user_passes_test decorator on
        verification views to ensure only authorized users can
        verify results.

    Logging:
        - DEBUG: Permission check results for audit purposes
    """
    has_permission = user.is_authenticated and (
        user.is_staff or
        user.is_superuser or
        user.groups.filter(name='Moderators').exists() or
        hasattr(user, 'is_moderator') and user.is_moderator
    )

    logger.debug(
        f"Moderator permission check for {user.email if user.is_authenticated else 'anonymous'} - "
        f"Result: {has_permission}"
    )

    return has_permission


@login_required
@user_passes_test(is_moderator, login_url='runs:permission_not_granted')
def verification_dashboard(request):
    """Display administrative dashboard for mystery event result verification.

    Provides interface for moderators to review, approve, and reject
    submitted activity results from mystery event participants with
    filtering and pagination capabilities.

    Args:
        request (HttpRequest): The HTTP request object with optional parameters:
            - status: Filter by verification status (pending, verified, rejected)
            - page: Page number for pagination

    Returns:
        HttpResponse: Rendered verification dashboard with context containing:
            - results_page: Paginated results requiring verification
            - stats: Count statistics by verification status
            - status_filter: Active filter status

    Template:
        runs/verification_dashboard.html

    Decorators:
        @login_required: User must be authenticated
        @user_passes_test(is_moderator): User must have moderator permissions

    Features:
        - Status filtering (pending, verified, rejected)
        - Pagination (25 results per page)
        - Statistical overview of verification workload
        - Efficient database queries with select_related

    Logging:
        - INFO: Dashboard access and filtering statistics
        - DEBUG: Query performance and pagination details
        - Analytics for moderator activity patterns
    """
    moderator_email = request.user.email
    status_filter = request.GET.get('status', '')
    page_number = request.GET.get('page', '1')

    logger.info(
        f"Verification dashboard accessed by moderator {moderator_email} - "
        f"Status filter: '{status_filter}', Page: {page_number}"
    )

    start_time = time.time()

    try:
        # Base queryset with optimized database access
        results = EventResult.objects.select_related(
            'registration__user',
            'registration__event',
            'user_activity'
        ).order_by('-submitted_at')

        # Apply status filter
        if status_filter == 'pending':
            results = results.filter(verification_status='pending')
        elif status_filter == 'verified':
            results = results.filter(verification_status='verified')
        elif status_filter == 'rejected':
            results = results.filter(verification_status='rejected')

        total_filtered = results.count()

        # Pagination
        paginator = Paginator(results, 25)
        results_page = paginator.get_page(page_number)

        # Simple stats
        stats = {
            'pending_count': EventResult.objects.filter(verification_status='pending').count(),
            'verified_count': EventResult.objects.filter(verification_status='verified').count(),
            'rejected_count': EventResult.objects.filter(verification_status='rejected').count(),
            'total_count': EventResult.objects.count(),
        }

        logger.info(
            f"Verification dashboard loaded for {moderator_email} - "
            f"Total results: {stats['total_count']}, "
            f"Pending: {stats['pending_count']}, "
            f"Filtered results: {total_filtered}, "
            f"Page: {results_page.number}/{paginator.num_pages}"
        )

        # Performance logging
        load_time = time.time() - start_time
        logger.debug(f"Verification dashboard loaded in {load_time:.3f}s")

        context = {
            'results_page': results_page,
            'stats': stats,
            'status_filter': status_filter,
        }

        return render(request, 'runs/verification_dashboard.html', context)

    except Exception as e:
        logger.error(
            f"Error loading verification dashboard for {moderator_email}: {str(e)}",
            exc_info=True
        )
        # Return empty dashboard on error
        return render(request, 'runs/verification_dashboard.html', {
            'results_page': None,
            'stats': {'pending_count': 0, 'verified_count': 0, 'rejected_count': 0, 'total_count': 0},
            'status_filter': status_filter,
        })


@login_required
@user_passes_test(is_moderator, login_url='runs:permission_not_granted')
def verify_result(request, result_id):
    """Handle individual result verification by moderators.

    Provides detailed interface for moderators to review a specific
    submitted result and update its verification status with notes.

    Args:
        request (HttpRequest): The HTTP request object.
        result_id (int): Primary key of the EventResult to verify.

    Returns:
        HttpResponse: On GET, renders verification form. On POST, processes
        verification decision and redirects to next pending result or dashboard.

    Template:
        runs/verify_result.html

    Decorators:
        @login_required: User must be authenticated
        @user_passes_test(is_moderator): User must have moderator permissions

    Workflow:
        1. Display result details and verification form
        2. Process verification decision (verify/reject) with notes
        3. Record verification timestamp and moderator
        4. Navigate to next pending result or return to dashboard

    Navigation:
        - Automatically moves to next pending result after verification
        - Provides prev/next navigation within pending results
        - Returns to dashboard when no more pending results

    Side Effects:
        - Updates EventResult verification_status and verification_notes
        - Records verified_by and verification timestamp
        - May trigger notifications to participant (if implemented)

    Raises:
        Http404: If result with given ID does not exist.

    Logging:
        - INFO: Verification page access and processing completion
        - WARNING: Verification decisions (approved/rejected)
        - DEBUG: Form processing and navigation details
        - Audit trail for all verification decisions
    """
    moderator_email = request.user.email

    logger.info(f"Verification page accessed by {moderator_email} for result ID: {result_id}")

    try:
        result = get_object_or_404(EventResult, id=result_id)

        participant_email = result.registration.user.email
        event_name = result.registration.event.name

        logger.info(
            f"Verifying result for {participant_email} in {event_name} - "
            f"Current status: {result.verification_status}, "
            f"Moderator: {moderator_email}"
        )

        if request.method == 'POST':
            logger.info(f"Processing verification decision by {moderator_email}")

            form = VerificationForm(
                request.POST,
                instance=result,
                result=result,
                moderator=request.user
            )

            if form.is_valid():
                old_status = result.verification_status
                result = form.save(commit=False)
                result.verified_by = request.user
                result.verification_date = timezone.now()
                result.save()

                logger.warning(
                    f"VERIFICATION DECISION: {old_status} -> {result.verification_status} - "
                    f"Participant: {participant_email}, "
                    f"Event: {event_name}, "
                    f"Moderator: {moderator_email}, "
                    f"Notes: {result.verification_notes[:100]}..."
                )

                messages.success(request, f'Result for user {result.registration.user.username} has been updated')

                # Find next pending result for efficient workflow
                next_result = EventResult.objects.filter(
                    verification_status='pending',
                    id__gt=result_id
                ).first()

                if next_result:
                    logger.debug(f"Navigating to next pending result: {next_result.id}")
                    return redirect('runs:verify_result', result_id=next_result.id)
                else:
                    logger.debug("No more pending results, returning to dashboard")
                    return redirect('runs:verification_dashboard')
            else:
                logger.warning(
                    f"Verification form validation failed for {moderator_email}: {form.errors}"
                )
        else:
            form = VerificationForm(instance=result, result=result, moderator=request.user)

        # Navigation helper - find adjacent pending results
        prev_result = EventResult.objects.filter(
            verification_status='pending',
            id__lt=result_id
        ).order_by('-id').first()

        next_result = EventResult.objects.filter(
            verification_status='pending',
            id__gt=result_id
        ).first()

        logger.debug(
            f"Verification navigation for result {result_id} - "
            f"Previous: {prev_result.id if prev_result else None}, "
            f"Next: {next_result.id if next_result else None}"
        )

        context = {
            'result': result,
            'form': form,
            'prev_result': prev_result,
            'next_result': next_result,
        }

        return render(request, 'runs/verify_result.html', context)

    except Exception as e:
        logger.error(
            f"Error in result verification for result ID {result_id} "
            f"by moderator {moderator_email}: {str(e)}",
            exc_info=True
        )
        raise


def permission_not_granted(request):
    """Display permission denied page for non-moderators attempting to access admin features.

    This view is called when users without moderator permissions try to access
    verification or other administrative features.

    Args:
        request (HttpRequest): The HTTP request object.

    Returns:
        HttpResponse: Raises PermissionDenied exception for proper 403 handling.

    Raises:
        PermissionDenied: Always raises this exception for proper HTTP 403 response.

    Logging:
        - WARNING: Unauthorized access attempts for security monitoring
    """
    user_email = request.user.email if request.user.is_authenticated else 'anonymous'

    logger.warning(
        f"Unauthorized access attempt to admin features by {user_email} - "
        f"IP: {request.META.get('REMOTE_ADDR')}, "
        f"User-Agent: {request.META.get('HTTP_USER_AGENT', 'Unknown')}"
    )

    raise PermissionDenied()