import logging
import random
from celery import shared_task
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.conf import settings
from datetime import timedelta, datetime

logger = logging.getLogger(__name__)
User = get_user_model()


@shared_task(bind=True, max_retries=5, default_retry_delay=60)
def send_race_start_notifications(self, event_id):
    try:
        logger.info(f"Starting race notification task for event {event_id}")

        from .services import notification_service
        result = notification_service.notify_race_participants_race_started(event_id)

        logger.info(f"Race notification task completed for event {event_id}")
        return result

    except Exception as e:
        logger.error(f"Race notification task failed for event {event_id}: {e}")

        if self.request.retries < self.max_retries:
            logger.info(f"Retrying race notification task for event {event_id} (attempt {self.request.retries + 1})")
            raise self.retry(countdown=60 * (2 ** self.request.retries))

        logger.error(f"Race notification task permanently failed for event {event_id} after {self.max_retries} retries")
        raise


@shared_task(bind=True, max_retries=5, default_retry_delay=30)
def send_result_notification(self, result_id, verification_status):
    try:
        logger.info(f"Starting result notification task: status {verification_status} for result {result_id}")

        from .services import notification_service
        result = notification_service.send_result_notification(result_id, verification_status)

        logger.info(f"Result notification task completed: status {verification_status} for result {result_id}")
        return result

    except Exception as e:
        logger.error(f"Result notification task failed: status {verification_status} for result {result_id}: {e}")

        if self.request.retries < self.max_retries:
            logger.info(f"Retrying result notification task (attempt {self.request.retries + 1})")
            raise self.retry(countdown=30 * (2 ** self.request.retries))

        logger.error(f"Result notification task permanently failed after {self.max_retries} retries")
        raise


@shared_task(bind=True, max_retries=5, default_retry_delay=10)
def send_tg_test_notification(self, user_id):
    """
    Celery task for sending test notification
    """
    try:
        logger.info(f"Starting test notification task for user {user_id}")

        from .services import notification_service
        result = notification_service.send_test_tg_notification(user_id)

        logger.info(f"Test notification task completed for user {user_id}")
        return result

    except Exception as e:
        logger.error(f"Test notification task failed for user {user_id}: {e}")

        if self.request.retries < self.max_retries:
            logger.info(f"Retrying test notification task (attempt {self.request.retries + 1})")
            raise self.retry(countdown=10)

        logger.error(f"Test notification task permanently failed for user {user_id}")
        raise


# ============================================================================
# Bulk operations
# ============================================================================

@shared_task(bind=True)
def send_bulk_announcement(self, message, user_ids=None):
    try:
        logger.info(f"Starting bulk announcement task")

        if user_ids:
            users = User.objects.filter(id__in=user_ids)
        else:
            users = User.objects.filter(is_active=True)

        logger.info(f"Bulk announcement task completed")

    except Exception as e:
        logger.error(f"Bulk announcement task failed: {e}")
        raise


def send_first_notification(event_id):
    logger.info(f"Sending first notification for event {event_id}")

    from .services import notification_service
    result = notification_service.send_triggered_event_notifications(event_id, type=6)

    logger.info(f"Race notification task completed for event {event_id}")
    return result


def send_second_notification(event_id):
    # Your notification logic here
    logger.info(f"Sending second notification for event {event_id}")

    from .services import notification_service
    result = notification_service.send_triggered_event_notifications(event_id, type=22)

    logger.info(f"Race notification task completed for event {event_id}")
    return result

@shared_task
def send_notification_for_triggered_event():
    try:
        logger.info(f"Checking if need to send 6 or 22 hour from start notification")

        from apps.runs.models import Event

        triggered_event = Event.objects.filter(
            trigger_time__isnull=False,
            is_cancelled=False,
            start_window__lte=timezone.now(),
            end_window__gte=timezone.now()
        )

        for event in triggered_event:

            current_time = timezone.now()

            should_send_first_message_time = event.trigger_time + timedelta(hours=6)
            should_send_second_message_time = event.trigger_time + timedelta(hours=22)

            # Check first notification
            if not event.first_notification_sent and current_time >= should_send_first_message_time:
                send_first_notification(event.id)
                event.first_notification_sent = True
                event.save(update_fields=['first_notification_sent'])

            # Check second notification
            if not event.second_notification_sent and current_time >= should_send_second_message_time:
                send_second_notification(event.id)
                event.second_notification_sent = True
                event.save(update_fields=['second_notification_sent'])

        logger.info(f"Bulk send_notification_for_triggered_event task completed")

    except Exception as e:
        logger.error(f"Bulk send_notification_for_triggered_event task failed: {e}")
        raise


# ============================================================================
# Auto trigger for events
# ============================================================================

@shared_task
def check_events_to_trigger():
    try:
        from apps.runs.models import Event

        events_waiting = Event.objects.filter(
            trigger_time__isnull=True,
            is_cancelled=False,
            start_window__lte=timezone.now(),
            end_window__gte=timezone.now()
        )

        for event in events_waiting:
            if should_trigger_now(event):
                try:
                    event.trigger_event()
                    logger.info(f"Auto-triggered event {event.id}")
                except Exception as e:
                    logger.error(f"Failed to auto-trigger event {event.id}: {e}")

        logger.info(f"Checked {events_waiting.count()} events for auto-triggering")

    except Exception as e:
        logger.error(f"Auto-trigger check failed: {e}")


def should_trigger_now(event) -> bool:
    """
    Calculate if event should trigger now based on equal probability 
    across all remaining 5-minute intervals
    """
    current_time = timezone.now()

    # Don't trigger if already triggered
    if event.trigger_time is not None:
        return False

    # todo consider this if do not want the race to start really soon

    is_past_50_percent = current_time > event.start_window + (event.end_window - event.start_window) * 0.5
    logger.info(f'Is event in last 50% of timezone? - {is_past_50_percent}')
    if not is_past_50_percent:
        return False

    # Trigger if past end date or and not triggered yet
    if current_time >= event.end_window:
        return True

    # Calculate remaining time
    time_remaining = event.end_window - current_time
    total_seconds_remaining = time_remaining.total_seconds()

    interval_duration = settings.CELERY_BEAT_TIME_SCHEDULE
    if total_seconds_remaining <= interval_duration:
        return True

    intervals_remaining = int(total_seconds_remaining // interval_duration)

    # Probability of triggering in this interval = 1/intervals_remaining
    probability = 1.0 / intervals_remaining

    # Compare with random value
    random_value = random.random()
    should_trigger = random_value < probability

    logger.info(f"Event {event.id}: {intervals_remaining} intervals left, "
          f"probability={probability:.6f}, random={random_value:.6f}, "
          f"trigger={should_trigger}")

    return should_trigger