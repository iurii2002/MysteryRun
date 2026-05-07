import pytz
import uuid
from freezegun import freeze_time
from decimal import Decimal
from datetime import datetime, timedelta

from django.test import TestCase, Client
from django.utils import timezone
from django.urls import reverse
from django.conf import settings
from django.db import IntegrityError

from unittest.mock import patch

from .models import Distance, Event, EventRegistration, UserActivity, StravaActivity, EventResult, StravaAccount
from .forms import EventRegistrationForm
from apps.users.models import CustomUser

"""
    MODELS TESTS
"""


"""
    For the tests:
        base_time = 18 June 2025 10:00:00
        start_window = 19 June 2025 10:00:00 -- self.base_time + timedelta(days=1)
        end_window = 25 June 2025 10:00:00 -- self.base_time + timedelta(days=7)
        trigger_time = 20 June 2025 10:00:00  -- self.base_time + timedelta(days=2)
"""

base_time = datetime(2025, 6, 18, 10, 0, 0, tzinfo=pytz.UTC)
start_window = base_time + timedelta(days=1)
end_window = base_time + timedelta(days=7)
trigger_time = base_time + timedelta(days=2)

before_start_window = start_window - timedelta(days=1)
after_start_window = start_window + timedelta(days=1)

before_end_window = end_window - timedelta(days=1)
after_end_window = end_window + timedelta(days=1)

before_trigger_time = trigger_time - timedelta(days=0.5)
during_trigger_period = trigger_time + timedelta(days=0.5)

class DistanceModelTests(TestCase):
    # no need for testing simple model
    pass

class EventModelTestCase(TestCase):
    """Test cases for Event model properties and methods."""

    @classmethod
    def setUpTestData(cls):
        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))

    def setUp(self):
        """Set up test data for Event model tests."""

        # Create test event with default values
        self.event = Event.objects.create(
            name="Test Mystery Run",
            description="A test mystery running event",
            start_window=start_window,
            end_window=end_window,
        )
        self.event.distances_available.add(self.distance_5k, self.distance_10k)

    def test_event_creation(self):
        """Test basic event creation and field values."""
        self.assertEqual(self.event.name, "Test Mystery Run")
        self.assertEqual(self.event.description, "A test mystery running event")
        self.assertEqual(self.event.start_window, start_window)
        self.assertEqual(self.event.end_window, end_window)

        self.assertEqual(self.event.event_running_window, 1)
        self.assertEqual(self.event.result_submission_window, 5)
        self.assertEqual(self.event.entry_fee, 0)

        self.assertTrue(self.event.allow_result_edits)
        self.assertFalse(self.event.is_registration_open)
        self.assertFalse(self.event.is_cancelled)
        self.assertFalse(self.event.allow_result_edits_after_end)
        self.assertIsNone(self.event.trigger_time)

    def test_event_str_representation(self):
        """Test string representation of event."""
        self.assertEqual(str(self.event), "Test Mystery Run")

    def test_distances_available_relationship(self):
        """Test many-to-many relationship with distances."""
        distances = list(self.event.distances_available.all())
        self.assertEqual(len(distances), 2)
        self.assertIn(self.distance_5k, distances)
        self.assertIn(self.distance_10k, distances)

    # Property Tests - is_upcoming

    @freeze_time(before_start_window)
    def test_is_upcoming_before_start_window(self):
        """Test is_upcoming when current time is before start window."""
        self.assertTrue(self.event.is_upcoming)

    @freeze_time(after_start_window)
    def test_is_upcoming_after_start_window(self):
        """Test is_upcoming when current time is after start window."""
        self.assertFalse(self.event.is_upcoming)

    @freeze_time(before_start_window)
    def test_is_not_upcoming_cancelled_event(self):
        """Test is_upcoming returns False for cancelled events."""
        self.event.is_cancelled = True
        self.event.save()
        self.assertFalse(self.event.is_upcoming)

    # Property Tests - is_running

    def test_is_not_running_not_triggered(self):
        """Test is_running when event hasn't been triggered."""
        self.assertIsNone(self.event.trigger_time)
        self.assertFalse(self.event.is_running)

    def test_is_not_running_cancelled_event(self):
        """Test is_running returns False for cancelled events."""
        self.event.trigger_time = trigger_time
        self.event.is_cancelled = True
        self.event.save()

        self.assertTrue(self.event.is_cancelled)

        # 1 hour after the trigger time
        with freeze_time(lambda: trigger_time + timedelta(hours=1)):
            self.assertFalse(self.event.is_running)

    @freeze_time(before_trigger_time)
    def test_is_not_running_before_trigger_time(self):
        """Test is_running before trigger time."""
        self.event.trigger_time = trigger_time
        self.event.save()

        self.assertFalse(self.event.is_running)

    @freeze_time(during_trigger_period)
    def test_is_running_within_running_window(self):
        """Test is_running when within the event running window."""
        self.event.trigger_time = trigger_time
        self.event.save()
        self.assertTrue(self.event.is_running)

    @freeze_time(trigger_time)
    def test_is_running_at_trigger_time(self):
        """Test is_running exactly at trigger time."""
        self.event.trigger_time = trigger_time
        self.event.save()
        self.assertTrue(self.event.is_running)

    def test_is_running_at_end_of_window(self):
        """Test is_running at the exact end of running window."""
        self.event.trigger_time = trigger_time
        self.event.save()

        with freeze_time(lambda: self.event.trigger_time + timedelta(days=self.event.event_running_window)): # Right at the end
            self.assertTrue(self.event.is_running)

    def test_is_not_running_after_window_ends(self):
        """Test is_running after the running window has ended."""
        self.event.trigger_time = trigger_time
        self.event.save()

        with freeze_time(lambda: self.event.trigger_time + timedelta(days=self.event.event_running_window) + timedelta(seconds=1)): # Just after end
            self.assertFalse(self.event.is_running)

    # Property Tests - is_finished

    def test_is_finished_after_running_window(self):
        """Test is_finished when after the running window."""
        self.event.trigger_time = trigger_time
        self.event.save()

        with freeze_time(lambda: self.event.trigger_time + timedelta(days=self.event.event_running_window) + timedelta(seconds=1)): # Just after end
            self.assertTrue(self.event.is_finished)

    def test_is_not_finished_during_running_window(self):
        """Test is_finished during the running window."""
        self.event.trigger_time = trigger_time
        self.event.save()

        with freeze_time(lambda: self.event.trigger_time + timedelta(days=self.event.event_running_window) - timedelta(seconds=1)): # Just before end
            self.assertFalse(self.event.is_finished)

    @freeze_time(during_trigger_period)
    def test_is_not_finished_not_triggered(self):
        """Test is_finished when event hasn't been triggered."""
        self.assertIsNone(self.event.trigger_time)
        self.assertFalse(self.event.is_finished)

    @freeze_time(during_trigger_period)
    def test_is_not_finished_cancelled_event(self):
        """Test is_finished returns False for cancelled events."""
        self.event.trigger_time = trigger_time
        self.event.is_cancelled = True
        self.event.save()

        self.assertFalse(self.event.is_finished)

    # Property Tests - is_waiting

    @freeze_time(after_start_window)
    def test_is_waiting_within_window_not_triggered(self):
        """Test is_waiting when within start/end window and not triggered."""
        self.assertTrue(self.event.is_waiting)

    @freeze_time(before_start_window)
    def test_is_not_waiting_before_start_window(self):
        """Test is_waiting when before start window."""
        self.assertFalse(self.event.is_waiting)

    @freeze_time(after_end_window)
    def test_is_not_waiting_after_end_window(self):
        """Test is_waiting when after end window."""
        self.assertFalse(self.event.is_waiting)

    @freeze_time(during_trigger_period)
    def test_is_not_waiting_already_triggered(self):
        """Test is_waiting returns False when event is already triggered."""
        self.event.trigger_time = trigger_time
        self.event.save()

        self.assertFalse(self.event.is_waiting)

    @freeze_time(after_start_window)
    def test_is_not_waiting_cancelled_event(self):
        """Test is_waiting returns False for cancelled events."""
        self.event.is_cancelled = True
        self.event.save()

        self.assertFalse(self.event.is_waiting)

    # Property Tests - get_event_running_window_end

    def test_get_event_running_window_end_with_trigger(self):
        """Test calculation of event running window end time."""
        self.event.trigger_time = trigger_time
        self.event.event_running_window = 3  # 3 days
        self.event.save()

        expected_end = trigger_time + timedelta(days=3)
        self.assertEqual(self.event.get_event_running_window_end, expected_end)

    def test_get_event_running_window_end_without_trigger(self):
        """Test get_event_running_window_end when not triggered."""
        self.assertIsNone(self.event.trigger_time)
        self.assertIsNone(self.event.get_event_running_window_end)

    def test_get_event_running_window_end_single_day(self):
        """Test calculation with default 1-day window."""
        self.event.trigger_time = trigger_time
        self.event.save()

        expected_end = trigger_time + timedelta(days=1)
        self.assertEqual(self.event.get_event_running_window_end, expected_end)


    # Property Tests - is_open_for_result_submission

    @freeze_time(during_trigger_period)
    def test_is_open_for_result_submission_during_event(self):
        """Test result submission is open during the event."""
        self.event.trigger_time = trigger_time
        self.event.save()

        self.assertTrue(self.event.is_open_for_result_submission)

    def test_is_open_for_result_submission_during_submission_window(self):
        """Test result submission is open during the additional submission window."""
        self.event.trigger_time = trigger_time
        self.event.save()

        # After event ends but within 5-day submission window
        with freeze_time(lambda: trigger_time + timedelta(days=3)):
            self.assertTrue(self.event.is_finished)
            self.assertTrue(self.event.is_open_for_result_submission)

    def test_is_open_for_result_submission_at_deadline(self):
        """Test result submission at the exact deadline."""
        self.event.trigger_time = trigger_time
        self.event.save()

        with freeze_time(lambda: trigger_time + timedelta(days=self.event.event_running_window) +
                                 timedelta(days=self.event.result_submission_window)):
            self.assertTrue(self.event.is_open_for_result_submission)

    def test_is_closed_for_result_submission_after_deadline(self):
        """Test result submission after the deadline."""
        self.event.trigger_time = trigger_time
        self.event.save()

        with freeze_time(lambda: trigger_time + timedelta(days=self.event.event_running_window) +
                                 timedelta(days=self.event.result_submission_window) + timedelta(seconds=1)):
            self.assertFalse(self.event.is_open_for_result_submission)


    @freeze_time(before_trigger_time)
    def test_is_not_open_for_result_submission_before_trigger(self):
        """Test result submission before event is triggered."""
        self.event.trigger_time = trigger_time
        self.event.save()

        self.assertFalse(self.event.is_open_for_result_submission)

    def test_is_not_open_for_result_submission_not_triggered(self):
        """Test result submission when event hasn't been triggered."""
        self.assertFalse(self.event.is_open_for_result_submission)

    @freeze_time(during_trigger_period)
    def test_is_not_open_for_result_submission_cancelled_event(self):
        """Test result submission returns False for cancelled events."""
        self.event.trigger_time = trigger_time
        self.event.is_cancelled = True
        self.event.save()

        self.assertFalse(self.event.is_open_for_result_submission)

    # Property Tests - status

    @freeze_time(after_end_window)
    def test_status_finished(self):
        """Test status returns 'finished' for completed events."""
        self.event.trigger_time = trigger_time
        self.event.save()

        with freeze_time(lambda: trigger_time + timedelta(days=self.event.event_running_window) + timedelta(seconds=1)):
            self.assertEqual(self.event.status, "finished")

    def test_status_cancelled(self):
        """Test status returns 'cancelled' for cancelled events."""
        self.event.is_cancelled = True
        self.event.save()
        self.assertEqual(self.event.status, "cancelled")

    @freeze_time(before_start_window)
    def test_status_upcoming(self):
        """Test status returns 'upcoming' for future events."""
        self.assertEqual(self.event.status, "upcoming")

    @freeze_time(during_trigger_period)
    def test_status_running(self):
        """Test status returns 'running' for active events."""
        self.event.trigger_time = trigger_time
        self.event.save()

        self.assertEqual(self.event.status, "running")

    @freeze_time(before_trigger_time)
    def test_status_waiting(self):
        """Test status returns 'waiting' for events in window but not triggered."""
        self.assertEqual(self.event.status, "waiting")

    def test_status_priority_cancelled_over_finished(self):
        """Test that cancelled status takes priority over finished."""
        self.event.trigger_time = trigger_time
        self.event.is_cancelled = True
        self.event.save()

        with freeze_time(lambda: trigger_time + timedelta(days=self.event.event_running_window) + timedelta(seconds = 1)):
            self.assertEqual(self.event.status, "cancelled")

    # Method Tests

    def test_get_registered_count_no_registrations(self):
        """Test get_registered_count with no registrations."""
        self.assertEqual(self.event.get_registered_count(), 0)

    def test_get_registered_count_with_registrations(self):
        """Test get_registered_count with multiple registrations."""

        user1 = CustomUser.objects.create(email="user1@test.com", password='testpassword1', username='user1')
        user2 = CustomUser.objects.create(email="user2@test.com", password='testpassword2', username='user2')

        EventRegistration.objects.create(event=self.event, user=user1, distance=self.distance_10k)
        EventRegistration.objects.create(event=self.event, user=user2, distance=self.distance_10k)

        self.assertEqual(self.event.get_registered_count(), 2)

    def test_get_total_distance_covered_no_results(self):
        """Test get_total_distance_covered with no results."""

        user1 = CustomUser.objects.create(email="user1@test.com", password='testpassword1', username='user1')
        user2 = CustomUser.objects.create(email="user2@test.com", password='testpassword2', username='user2')

        event_registration1 = EventRegistration.objects.create(event=self.event, user=user1, distance=self.distance_10k)
        event_registration2 = EventRegistration.objects.create(event=self.event, user=user2, distance=self.distance_10k)

        EventResult.objects.create(registration=event_registration1, distance=10.5,
                                                  net_time_seconds=1000, gross_time_seconds=2000,
                                                  verification_status='pending')
        EventResult.objects.create(registration=event_registration2, distance=15,
                                                  net_time_seconds=2000, gross_time_seconds=4000,
                                                  verification_status='verified' )

        self.assertEqual(self.event.get_total_distance_covered(), 25.5)

class EventRegistrationModelTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.distance_21k = Distance.objects.create(name="half-marathon", distance_km=Decimal('21.095'))

        # Create test event
        cls.event = Event.objects.create(
            name="Test Mystery Run",
            description="A test mystery running event",
            start_window=start_window,
            end_window=end_window,
        )

        cls.event.distances_available.add(cls.distance_5k, cls.distance_10k, cls.distance_21k)

        cls.user1 = CustomUser.objects.create(email="user1@test.com", password='testpassword1', username='user1')
        cls.user2 = CustomUser.objects.create(email="user2@test.com", password='testpassword2', username='user2')

    def setUp(self):
        """Set up test data for EventRegistration model tests."""
        self.registration = EventRegistration.objects.create(
            user=self.user1,
            event=self.event,
            distance=self.distance_5k,
            notes="Test registration notes"
        )

    def test_event_registration_creation(self):
        """Test basic event registration creation and field values."""
        self.assertEqual(self.registration.user, self.user1)
        self.assertEqual(self.registration.event, self.event)
        self.assertEqual(self.registration.distance, self.distance_5k)
        self.assertEqual(self.registration.status, 'pending_payment')
        self.assertEqual(self.registration.notes, "Test registration notes")
        self.assertTrue(self.registration.public_participation)
        self.assertTrue(self.registration.receive_notifications)
        self.assertFalse(self.registration.has_completed)
        self.assertIsNone(self.registration.confirmation_date)

    def test_registration_uuid_generation(self):
        """Test that UUID is automatically generated."""
        self.assertIsInstance(self.registration.id, uuid.UUID)
        self.assertIsNotNone(self.registration.id)

    def test_registration_str_representation(self):
        """Test string representation of registration."""
        expected = f"{self.user1.email} - {self.distance_5k}"
        self.assertEqual(str(self.registration), expected)

    def test_registration_timestamps(self):
        """Test that timestamps are set correctly."""
        self.assertIsNotNone(self.registration.registration_date)
        self.assertIsInstance(self.registration.registration_date, datetime)

        # Registration date should be recent (within last minute)
        time_diff = timezone.now() - self.registration.registration_date
        self.assertLess(time_diff.total_seconds(), 60)

    # Status Tests

    def test_default_status(self):
        """Test that default status is pending_payment."""
        self.assertEqual(self.registration.status, 'pending_payment')

    def test_all_status_choices(self):
        """Test all possible status values."""
        statuses = ['pending_payment', 'confirmed', 'cancelled', 'refunded']

        for status in statuses:
            self.registration.status = status
            self.registration.save()
            self.registration.refresh_from_db()
            self.assertEqual(self.registration.status, status)

    def test_get_status_method(self):
        """Test get_status method returns human-readable status."""
        status_mappings = {
            'pending_payment': 'Pending Payment',
            'confirmed': 'Confirmed',
            'cancelled': 'Cancelled',
            'refunded': 'Refunded'
        }

        for status_code, status_display in status_mappings.items():
            self.registration.status = status_code
            self.assertEqual(self.registration.get_status(), status_display)

    # Confirmation Tests

    def test_confirm_registration_method(self):
        """Test confirm_registration method."""
        # Initially pending payment with no confirmation date
        self.assertEqual(self.registration.status, 'pending_payment')

        # Confirm registration
        self.registration.confirm_registration()

        # Check that status and confirmation date are updated
        self.assertEqual(self.registration.status, 'confirmed')

    # Registration Number Tests

    def test_generate_registration_number_5k(self):
        """Test registration number generation for 5K distance."""
        reg_number = self.registration.generate_registration_number()

        # Should be format: distance_code + sequential_number
        # 5K -> "05" + "001" = "05001"
        self.assertEqual(reg_number, "05001")
        self.assertEqual(self.registration.registration_number, "05001")

    def test_generate_registration_number_10k(self):
        """Test registration number generation for 10K distance."""
        registration_10k = EventRegistration.objects.create(
            user=self.user2,
            event=self.event,
            distance=self.distance_10k
        )

        reg_number = registration_10k.generate_registration_number()

        # 10K -> "10" + "001" = "10001"
        self.assertEqual(reg_number, "10001")

    def test_generate_registration_number_half_marathon(self):
        """Test registration number generation for half marathon (21K)."""
        registration_21k = EventRegistration.objects.create(
            user=self.user2,
            event=self.event,
            distance=self.distance_21k
        )

        reg_number = registration_21k.generate_registration_number()

        # 21K -> "21" + "001" = "21001"
        self.assertEqual(reg_number, "21001")

    def test_generate_registration_number_sequential(self):
        """Test sequential registration number generation for same distance."""
        # First registration already exists for 5K (05001)

        # Create second 5K registration
        registration_2 = EventRegistration.objects.create(
            user=self.user2,
            event=self.event,
            distance=self.distance_5k
        )

        reg_number_2 = registration_2.generate_registration_number()

        # Should be 05002 (second registration for 5K)
        self.assertEqual(reg_number_2, "05002")

    def test_generate_registration_number_different_events(self):
        """Test that registration numbers restart for different events."""
        # Create another event
        event2 = Event.objects.create(
            name="Second Event",
            start_window=base_time + timedelta(days=10),
            end_window=base_time + timedelta(days=17),
        )
        event2.distances_available.add(self.distance_5k)

        # Create registration for second event
        registration_event2 = EventRegistration.objects.create(
            user=self.user2,
            event=event2,
            distance=self.distance_5k
        )

        reg_number = registration_event2.generate_registration_number()

        # Should start from 001 again for the new event
        self.assertEqual(reg_number, "05001")

    def test_generate_registration_number_idempotent(self):
        """Test that calling generate_registration_number multiple times doesn't change the number."""
        # Generate first time
        reg_number_1 = self.registration.generate_registration_number()

        # Generate again
        reg_number_2 = self.registration.generate_registration_number()

        # Should be the same
        self.assertEqual(reg_number_1, reg_number_2)
        self.assertEqual(reg_number_1, "05001")

    def test_generate_registration_number_with_existing_number(self):
        """Test that existing registration number is preserved."""
        # Manually set a registration number
        self.registration.registration_number = "CUSTOM123"
        self.registration.save()

        # Try to generate - should keep existing number
        reg_number = self.registration.generate_registration_number()

        self.assertEqual(reg_number, "CUSTOM123")
        self.assertEqual(self.registration.registration_number, "CUSTOM123")

    def test_has_result_property_false(self):
        """Test has_result property when no result exists."""
        self.assertFalse(self.registration.has_result)

    def test_has_result_property_true(self):
        """Test has_result property when result exists."""
        event_result = EventResult.objects.create(registration=self.registration, distance=10.5,
                                                  net_time_seconds=1000, gross_time_seconds=2000,
                                                  verification_status='pending')

        # Use hasattr since that's what the property checks
        self.assertTrue(self.registration.has_result)

    def test_result_status_no_result(self):
        """Test result_status method when no result exists."""
        self.assertIsNone(self.registration.result_status())

    def test_result_status_with_result(self):
        """Test result_status method when result exists."""
        # Mock the event_result with a status
        event_result = EventResult.objects.create(registration=self.registration, distance=10.5,
                                                  net_time_seconds=1000, gross_time_seconds=2000,
                                                  verification_status='completed')

        self.assertEqual(self.registration.result_status(), 'completed')

    # Constraint and Validation Tests

    def test_unique_user_event_constraint(self):
        """Test that a user can only register once per event."""
        # Try to create duplicate registration
        with self.assertRaises(IntegrityError):
            EventRegistration.objects.create(
                user=self.user1,  # Same user
                event=self.event,  # Same event
                distance=self.distance_10k  # Different distance doesn't matter
            )

    def test_multiple_events_same_user_allowed(self):
        """Test that same user can register for different events."""
        # Create another event
        event2 = Event.objects.create(
            name="Another Mystery Run",
            start_window=base_time + timedelta(days=10),
            end_window=base_time + timedelta(days=17),
        )
        event2.distances_available.add(self.distance_5k)

        # Should be able to register for different event
        registration2 = EventRegistration.objects.create(
            user=self.user1,  # Same user
            event=event2,  # Different event
            distance=self.distance_5k
        )

        self.assertNotEqual(self.registration.event, registration2.event)
        self.assertEqual(self.registration.user, registration2.user)

    def test_multiple_users_same_event_allowed(self):
        """Test that multiple users can register for same event."""
        # Should be able to register different user for same event
        registration2 = EventRegistration.objects.create(
            user=self.user2,  # Different user
            event=self.event,  # Same event
            distance=self.distance_5k
        )

        self.assertEqual(self.registration.event, registration2.event)
        self.assertNotEqual(self.registration.user, registration2.user)

class UserActivityModelTests(TestCase):
    # no need for testing simple model
    pass

class StravaActivityModelTests(TestCase):
    # no need for testing simple model
    pass

class EventResultModelTests(TestCase):
    pass

"""
    VIEWS TESTS
"""

class ViewsTesting(TestCase):
    """Test cases for views"""

    @classmethod
    def setUpTestData(cls):

        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.distance_21k = Distance.objects.create(name="half-marathon", distance_km=Decimal('21.095'))

        # Create test events
        cls.event1 = Event.objects.create(name="Test Mystery Run", description="A test mystery running event",
                                           start_window=start_window, end_window=end_window)
        cls.event2 = Event.objects.create(name="Another Test Mystery Run", description="An Another test mystery running event",
                                           start_window=start_window, end_window=end_window)

        cls.event1.distances_available.add(cls.distance_5k, cls.distance_10k)
        cls.event2.distances_available.add(cls.distance_5k, cls.distance_21k)

        cls.user1 = CustomUser.objects.create_user(email="user1@test.com", password='testpassword1', username='user1')

    def setUp(self):
        """Set up test data"""
        self.client = Client()

    @freeze_time(before_start_window)
    def test_uses_correct_template_for_finished_event(self):
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertTemplateUsed(response, 'runs/upcoming_events.html')

    @freeze_time(before_start_window)
    def test_events_page_redirects_to_upcoming(self):
        response = self.client.get('/events/')
        self.assertRedirects(response, "/events/upcoming/")

    @freeze_time(before_start_window)
    def test_upcoming_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)

    @freeze_time(before_start_window)
    def test_upcoming_render_for_authenticated_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)

    @freeze_time(before_start_window)
    def test_upcoming_races_shown_for_anonymous_user(self):
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['upcoming_events']), 2)


    @freeze_time(before_start_window)
    def test_upcoming_races_shown_for_authenticated_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['upcoming_events']), 2)

    @freeze_time(before_start_window)
    def test_old_races_not_shown_for_anonymous_user(self):
        Event.objects.create(name="OLD Test Mystery Run", description="An Another test mystery running event",
                             start_window=start_window - timedelta(days=500),
                             end_window=end_window - timedelta(days=400))
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        total_events = Event.objects.count()
        self.assertEqual(total_events, 3)
        self.assertEqual(len(response.context['upcoming_events']), 2)

    @freeze_time(before_start_window)
    def test_old_races_not_shown_for_authenticated_user(self):
        self.client.force_login(self.user1)
        Event.objects.create(name="OLD Test Mystery Run", description="An Another test mystery running event",
                             start_window=start_window - timedelta(days=500),
                             end_window=end_window - timedelta(days=400))
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        total_events = Event.objects.count()
        self.assertEqual(total_events, 3)
        self.assertEqual(len(response.context['upcoming_events']), 2)

    def test_upcoming_render_without_events_for_anonymous_user(self):
        self.event1.delete()
        self.event2.delete()
        total_events = Event.objects.count()
        self.assertEqual(total_events, 0)
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['upcoming_events']), 0)

    def test_upcoming_render_without_events_for_authenticated_user(self):
        self.client.force_login(self.user1)
        self.event1.delete()
        self.event2.delete()
        total_events = Event.objects.count()
        self.assertEqual(total_events, 0)
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['upcoming_events']), 0)

    def test_no_registered_events_for_anonymous_user(self):
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['user_registered_events']), 0)

    def test_registered_events_for_authenticated_user(self):
        self.client.force_login(self.user1)
        EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes")
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['user_registered_events']), 1)

    def test_registered_events_highlighted_for_authenticated_user(self):
        self.client.force_login(self.user1)
        EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes")
        response = self.client.get(reverse('runs:upcoming_events'), follow=True)
        self.assertEqual(len(response.context['user_registered_events']), 1)
        self.assertNotContains(response, 'You\'re registered! Stay ready for the call.')

    def test_past_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:past_events'), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_past_render_for_authenticated_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:past_events'), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_past_render_without_events(self):
        response = self.client.get(reverse('runs:past_events'), follow=True)
        self.event1.delete()
        self.event2.delete()
        total_events = Event.objects.count()
        self.assertEqual(total_events, 0)
        self.assertEqual(response.status_code, 200)

    @freeze_time(before_start_window)
    def test_shows_past_events(self):
        Event.objects.create(name="OLD Test Mystery Run", description="An Another test mystery running event",
                             start_window=start_window - timedelta(days=500),
                             end_window=end_window - timedelta(days=400), trigger_time = trigger_time - timedelta(days=400))
        response = self.client.get(reverse('runs:past_events'), follow=True)
        total_events = Event.objects.count()
        self.assertEqual(total_events, 3)
        self.assertEqual(len(response.context['past_events']), 1)

    def test_event_detail_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_event_detail_for_authenticated_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_404_for_non_event_detail_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 55555}), follow=True)
        self.assertEqual(response.status_code, 404)

    def test_404_for_non_event_detail_render_for_authenticated_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 5555}), follow=True)
        self.assertEqual(response.status_code, 404)

    def test_display_distances(self):
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 1}), follow=True)
        distances_in_context = response.context['distances'].all()
        self.assertIn(self.distance_5k, distances_in_context)
        self.assertIn(self.distance_10k, distances_in_context)
        self.assertNotIn(self.distance_21k, distances_in_context)

    @freeze_time(before_start_window)
    def test_display_registration_status_for_authorized_registered_user(self):
        self.client.force_login(self.user1)
        EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes")
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.context['user_registered'], True)
        self.assertContains(response, 'You\'re Registered!')

    def test_display_registration_status_for_authorized_notregistered_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.context['user_registered'], False)
        self.assertNotContains(response, 'You\'re Registered!')

    @freeze_time(before_start_window)
    def test_display_registration_status_anonymous_user(self):
        response = self.client.get(reverse('runs:event_detail', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.context['user_registered'], False)
        self.assertContains(response, 'Ready to Begin?')

class EventResultsTesting(TestCase):
    """Test cases for views"""

    @classmethod
    def setUpTestData(cls):

        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.distance_21k = Distance.objects.create(name="half-marathon", distance_km=Decimal('21.095'))


        # Create test events
        cls.current_event = Event.objects.create(name="Test Mystery Run", description="A test mystery running event",
                                                 start_window=start_window, end_window=end_window, trigger_time=trigger_time)

        old_event_trigger_time = trigger_time - timedelta(days=500)
        cls.old_event = Event.objects.create(name="OLD Test Mystery Run", description="An Another test mystery running event",
                             start_window=start_window - timedelta(days=500),
                             end_window=end_window - timedelta(days=500), trigger_time = old_event_trigger_time)

        cls.current_event.distances_available.add(cls.distance_5k, cls.distance_10k)
        cls.old_event.distances_available.add(cls.distance_5k, cls.distance_21k)

        # Create users
        cls.user1 = CustomUser.objects.create_user(email="user1@test.com", password='testpassword1', username='user1')
        cls.user2 = CustomUser.objects.create_user(email="user2@test.com", password='testpassword2', username='user2')
        cls.user3 = CustomUser.objects.create_user(email="user3@test.com", password='testpassword3', username='user3')
        cls.user4 = CustomUser.objects.create_user(email="user4@test.com", password='testpassword4', username='user4')

        # Create users registrations in old event
        cls.registration1 = EventRegistration.objects.create(user=cls.user1, event=cls.old_event, distance=cls.distance_5k,
                                         notes="Test registration notes", status='confirmed')
        cls.registration2 = EventRegistration.objects.create(user=cls.user2, event=cls.old_event, distance=cls.distance_5k,
                                         notes="Test registration notes", status='confirmed')
        cls.registration3 = EventRegistration.objects.create(user=cls.user3, event=cls.old_event, distance=cls.distance_5k,
                                         notes="Test registration notes", status='confirmed')
        cls.registration4 = EventRegistration.objects.create(user=cls.user4, event=cls.old_event, distance=cls.distance_21k,
                                         notes="Test registration 21k", status='confirmed')

        # Add user manual activity to old event
        UserActivity.objects.create(user=cls.user1, source='manual', distance_km=15,
                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                    start_time=old_event_trigger_time + timedelta(seconds=1000),
                                    end_time=old_event_trigger_time + timedelta(seconds=7240))

        UserActivity.objects.create(user=cls.user2, source='manual', distance_km=10,
                                    time_duration=timedelta(seconds=8240), event_time_trimmed=timedelta(seconds=3240),
                                    start_time=old_event_trigger_time + timedelta(seconds=2000),
                                    end_time=old_event_trigger_time + timedelta(seconds=10240))

        UserActivity.objects.create(user=cls.user3, source='manual', distance_km=5,
                                    time_duration=timedelta(seconds=6000), event_time_trimmed=timedelta(seconds=3240),
                                    start_time=old_event_trigger_time + timedelta(seconds=50_000),
                                    end_time=old_event_trigger_time + timedelta(seconds=56_000))

        UserActivity.objects.create(user=cls.user4, source='manual', distance_km=45,
                                    time_duration=timedelta(seconds=12240), event_time_trimmed=timedelta(seconds=8240),
                                    start_time=old_event_trigger_time + timedelta(seconds=1),
                                    end_time=old_event_trigger_time + timedelta(seconds=12245))

    @freeze_time(after_end_window + timedelta(days=1000))
    def test_uses_correct_template_for_finished_event(self):
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.current_event.id}), follow=True)
        self.assertTemplateUsed(response, 'runs/event_result.html')

    # logic changed
    # @freeze_time(during_trigger_period)
    # def test_uses_correct_template_for_not_finished_event(self):
    #     response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.current_event.id}), follow=True)
    #     self.assertTemplateUsed(response, 'runs/event_results_unavailable.html')

    def test_event_result_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_event_result_for_authenticated_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_404_for_non_event_result_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': 55555}), follow=True)
        self.assertEqual(response.status_code, 404)

    def test_render_for_past_event(self):
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_render_for_cancelled_event(self):
        self.old_event.is_cancelled = True
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_result_available_for_past_events(self):
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        self.assertNotContains(response, 'Results Not Available')

    def test_user_rank_not_available_for_anonymous_user(self):
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        user_result = response.context['user_data']
        self.assertIsNone(user_result['user_result'])
        self.assertIsNone(user_result['user_rank'])
        self.assertIsNone(user_result['total_participants_in_user_event'])

    def test_number_of_participants_calculated_correctly_total_stats(self):
        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        stats = response.context['stats']
        self.assertEqual(stats['total_participants'], 4)

    def test_number_of_finishers_calculated_correctly_total_stats(self):
        event_result1 =  EventResult.objects.filter(registration=self.registration1).first()
        if event_result1:
            event_result1.verification_status = 'verified'
            event_result1.save()

        event_result2 = EventResult.objects.filter(registration=self.registration2).first()
        if event_result2:
            event_result2.verification_status = 'verified'
            event_result2.save()

        # event_result3 not verified

        event_result4 = EventResult.objects.filter(registration=self.registration4).first()
        if event_result4:
            event_result4.verification_status = 'verified'
            event_result4.save()

        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        stats = response.context['stats']

        self.assertEqual(stats['finishers_count'], 3)
        self.assertEqual(stats['dnf_count'], 0)
        self.assertEqual(stats['pending_results'], 1)

    def test_event_stats_calculated_correctly_for_verified_results_total_stats(self):
        event_result1 =  EventResult.objects.filter(registration=self.registration1).first()
        if event_result1:
            event_result1.verification_status = 'verified'
            event_result1.save()

        event_result2 = EventResult.objects.filter(registration=self.registration2).first()
        if event_result2:
            event_result2.verification_status = 'verified'
            event_result2.save()

        # event_result3 not verified

        event_result4 = EventResult.objects.filter(registration=self.registration4).first()
        if event_result4:
            event_result4.verification_status = 'verified'
            event_result4.save()


        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        stats = response.context['stats']

        self.assertEqual(stats['total_participants'], 4)
        self.assertEqual(stats['total_net_time'], 3240 + 3240 + 8240)
        self.assertEqual(stats['total_distance_covered'], 5 + 5 + 21.095)

    def test_event_net_time_calculated_correctly_total_stats(self):
        event_result1 =  EventResult.objects.filter(registration=self.registration1).first()
        if event_result1:
            event_result1.verification_status = 'verified'
            event_result1.save()

        event_result2 = EventResult.objects.filter(registration=self.registration2).first()
        if event_result2:
            event_result2.verification_status = 'verified'
            event_result2.save()

        # event_result3 not verified

        event_result4 = EventResult.objects.filter(registration=self.registration4).first()
        if event_result4:
            event_result4.verification_status = 'verified'
            event_result4.save()

        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        stats = response.context['stats']

        self.assertEqual(stats['total_net_time'], 3240 + 3240 + 8240)

    def test_event_distance_calculated_correctly_total_stats(self):
        event_result1 =  EventResult.objects.filter(registration=self.registration1).first()
        if event_result1:
            event_result1.verification_status = 'verified'
            event_result1.save()

        event_result2 = EventResult.objects.filter(registration=self.registration2).first()
        if event_result2:
            event_result2.verification_status = 'verified'
            event_result2.save()

        # event_result3 not verified

        event_result4 = EventResult.objects.filter(registration=self.registration4).first()
        if event_result4:
            event_result4.verification_status = 'verified'
            event_result4.save()

        response = self.client.get(reverse('runs:event_result', kwargs={'event_id': self.old_event.id}), follow=True)
        stats = response.context['stats']

        self.assertEqual(stats['total_distance_covered'], 5 + 5 + 21.095)

class EventRegistrationTesting(TestCase):

    @classmethod
    def setUpTestData(cls):
        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.distance_21k = Distance.objects.create(name="half-marathon", distance_km=Decimal('21.095'))

        # Create test events
        cls.event_registration_open = Event.objects.create(name="Test Mystery Run", description="A test mystery running event",
                                          start_window=start_window, end_window=end_window, is_registration_open=True)
        cls.event_registration_closed = Event.objects.create(name="Another Test Mystery Run",
                                          description="An Another test mystery running event",
                                          start_window=start_window, end_window=end_window, is_registration_open=False)

        cls.event_registration_open.distances_available.add(cls.distance_5k, cls.distance_10k)
        cls.event_registration_closed.distances_available.add(cls.distance_5k, cls.distance_21k)

        cls.user1 = CustomUser.objects.create_user(email="user1@test.com", password='testpassword1', username='user1')

    def setUp(self):
        """Set up test data"""
        self.client = Client()

    def test_uses_correct_template_open_registration(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        self.assertTemplateUsed(response, 'runs/event_registration.html')

    def test_redirected_closed_registration(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_closed.id}), follow=True)
        self.assertRedirects(response, f'/events/{self.event_registration_closed.id}/')

    def test_anonymous_user_redirected_to_login(self):
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        self.assertRedirects(response, f"/accounts/login/?next=/events/{self.event_registration_open.id}/register/")

    def test_authenticated_user_access_login(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_return_404_if_event_does_not_exist_and_log_in(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': 10000}), follow=True)
        self.assertEqual(response.status_code, 404)

    def test_correct_event_data_in_context(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        event_html = response.context['event']
        event_db = Event.objects.get(id = self.event_registration_open.id)
        self.assertEqual(event_html, event_db)

    def test_registration_from_in_context(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        form_in_html = response.context['form']
        self.assertTrue(type(form_in_html) == EventRegistrationForm)

    def test_already_registered_in_context(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        already_registered_in_html = response.context['already_registered']
        self.assertIsNotNone(already_registered_in_html)

    def test_registration_closed_in_context(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        registration_closed_in_html = response.context['registration_closed']
        self.assertIsNotNone(registration_closed_in_html)

    def test_is_finished_in_context(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        is_finished_in_html = response.context['is_finished']
        self.assertIsNotNone(is_finished_in_html)

    def test_distances_in_context(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        distances_in_html = response.context['distances']
        self.assertIsNotNone(distances_in_html)

    def test_user_not_registered_in_context(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        already_registered_in_html = response.context['already_registered']
        self.assertFalse(already_registered_in_html)

    def test_warning_if_registration_closed(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_closed.id}), follow=True)
        self.assertContains(response, 'Registration is currently closed for this event.')

    def test_warning_if_already_registratered_closed(self):
        EventRegistration.objects.create(user=self.user1, event=self.event_registration_open, status='confirmed', distance=self.distance_21k)
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:event_registration', kwargs={'event_id': self.event_registration_open.id}), follow=True)
        self.assertContains(response, 'You are already registered for this event.')

class SubmitResultTesting(TestCase):
    @classmethod
    def setUpTestData(cls):

        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.distance_21k = Distance.objects.create(name="half-marathon", distance_km=Decimal('21.095'))

        # Create test events
        cls.current_event = Event.objects.create(name="Test Mystery Run", description="A test mystery running event",
                                                 start_window=start_window, end_window=end_window, trigger_time=trigger_time)

        cls.current_event.distances_available.add(cls.distance_5k, cls.distance_10k)

        # Create users
        cls.user1 = CustomUser.objects.create_user(email="user1@test.com", password='testpassword1', username='user1')

        # Create users registrations in old event
        cls.registration1 = EventRegistration.objects.create(user=cls.user1, event=cls.current_event, distance=cls.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        old_event_trigger_time = trigger_time - timedelta(days=500)
        # Add user manual activity to old event
        UserActivity.objects.create(user=cls.user1, source='manual', distance_km=15,
                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                    start_time=old_event_trigger_time + timedelta(seconds=1000),
                                    end_time=old_event_trigger_time + timedelta(seconds=7240))

    @freeze_time(during_trigger_period)
    def test_uses_correct_template_for_current_event(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:submit_result', kwargs={'event_id': self.current_event.id}), follow=True)
        self.assertTemplateUsed(response, 'runs/submit_result.html')

    def test_event_result_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:submit_result', kwargs={'event_id': 1}))
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(response, '/accounts/login/?next=' + (reverse('runs:submit_result', kwargs={'event_id': 1})))

    def test_event_result_for_authenticated_user(self):
        self.client.force_login(self.user1)
        response = self.client.get(reverse('runs:submit_result', kwargs={'event_id': 1}), follow=True)
        self.assertEqual(response.status_code, 200)

class UserDashboardTesting(TestCase):

    @classmethod
    def setUpTestData(cls):

        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.distance_21k = Distance.objects.create(name="half-marathon", distance_km=Decimal('21.095'))

        # Create test events
        cls.current_event = Event.objects.create(name="Test Mystery Run", description="A test mystery running event",
                                                 start_window=start_window, end_window=end_window, trigger_time=trigger_time)

        cls.current_event.distances_available.add(cls.distance_5k, cls.distance_10k)

        # Create users
        cls.moderator = CustomUser.objects.create_user(email="user1@test.com", password='testpassword1', username='user1', is_moderator=True)

        # Create users registrations in old event
        cls.registration1 = EventRegistration.objects.create(user=cls.moderator, event=cls.current_event, distance=cls.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        # Add user manual activity to old event
        UserActivity.objects.create(user=cls.moderator, source='manual', distance_km=15,
                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                    start_time=trigger_time + timedelta(seconds=1000),
                                    end_time=trigger_time + timedelta(seconds=7240))


    def test_event_result_render_for_anonymous_user(self):
        response = self.client.get(reverse('runs:verification_dashboard'), follow=True)
        self.assertRedirects(response, f"/accounts/login/?next=/events/verification/")

    def test_event_result_for_authenticated_user(self):
        self.client.force_login(self.moderator)
        response = self.client.get(reverse('runs:verification_dashboard'))
        self.assertEqual(response.status_code, 200)

class UserEventResultVerificationTesting(TestCase):

    @classmethod
    def setUpTestData(cls):

        # Create test distances
        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.distance_21k = Distance.objects.create(name="half-marathon", distance_km=Decimal('21.095'))

        # Create test events
        cls.current_event = Event.objects.create(name="Test Mystery Run", description="A test mystery running event",
                                                 start_window=start_window, end_window=end_window, trigger_time=trigger_time)

        cls.current_event.distances_available.add(cls.distance_5k, cls.distance_10k)

        # Create users
        cls.moderator = CustomUser.objects.create_user(email="user1@test.com", password='testpassword1', username='user1', is_moderator=True)

        # Create users registrations in old event
        cls.registration1 = EventRegistration.objects.create(user=cls.moderator, event=cls.current_event, distance=cls.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        # Add user manual activity to old event
        UserActivity.objects.create(user=cls.moderator, source='manual', distance_km=15,
                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                    start_time=trigger_time + timedelta(seconds=1000),
                                    end_time=trigger_time + timedelta(seconds=7240))

    def test_event_result_render_for_anonymous_user(self):
        result = EventResult.objects.get()
        response = self.client.get(reverse('runs:verify_result', kwargs={'result_id': result.id}), follow=True)
        self.assertRedirects(response, f"/accounts/login/?next=/events/verification/result/{result.id}/")

    def test_event_result_for_authenticated_user(self):
        result = EventResult.objects.get()
        self.client.force_login(self.moderator)
        response = self.client.get(reverse('runs:verify_result', kwargs={'result_id': result.id}))
        self.assertEqual(response.status_code, 200)

"""
    SIGNAL TESTS
"""

class SignalTesting(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.base_time = datetime(2025, 7, 1, 9, 0, 0, tzinfo=pytz.UTC)
        cls.start_window = cls.base_time + timedelta(days=1)
        cls.end_window = cls.base_time + timedelta(days=7)
        cls.trigger_time = cls.base_time + timedelta(days=2)

        cls.strava_activity_start_date = '2025-07-03T13:10:00Z'

        cls.distance_5k = Distance.objects.create(name="5K", distance_km=Decimal('5.000'))
        cls.distance_10k = Distance.objects.create(name="10K", distance_km=Decimal('10.000'))
        cls.event1 = Event.objects.create(name="Test Mystery Run", description="A test mystery running event",
                                           start_window=cls.start_window, end_window=cls.end_window, trigger_time=cls.trigger_time)
        cls.event1.distances_available.add(cls.distance_5k, cls.distance_10k)

        cls.user1 = CustomUser.objects.create_user(email="user1@test.com", password='testpassword1', username='user1')
        cls.strava_account = StravaAccount.objects.create(user=cls.user1, athlete_id='324786278534587', access_token='',
                                                          refresh_token='', token_expires_at=base_time)

    # MANUAL

    def test_signal_create_event_result_if_in_time_window_and_registered(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        user_activity = UserActivity.objects.create(user=self.user1, source='manual', distance_km=15,
                                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                                    start_time=self.trigger_time + timedelta(seconds=1),
                                                    end_time=self.trigger_time + timedelta(seconds=6240))

        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertEqual(event_result.user_activity, user_activity)

    def test_signal_not_create_event_result_if_started_before_time_window(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes", status='confirmed')
        UserActivity.objects.create(user=self.user1, source='manual', distance_km=15,
                                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                                    start_time=self.trigger_time - timedelta(seconds=1),
                                                    end_time=self.trigger_time + timedelta(seconds=6240))

        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertIsNone(event_result)

    def test_signal_not_create_event_result_if_ended_after_time_window(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        UserActivity.objects.create(user=self.user1, source='manual', distance_km=15,
                                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                                    start_time=self.trigger_time + timedelta(seconds=1),
                                                    end_time=self.trigger_time + timedelta(seconds=999999))
        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertIsNone(event_result)

    def test_signal_not_create_event_result_if_distance_to_short(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        UserActivity.objects.create(user=self.user1, source='manual', distance_km=2,
                                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                                    start_time=self.trigger_time + timedelta(seconds=1),
                                                    end_time=self.trigger_time + timedelta(seconds=999999))
        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertIsNone(event_result)

    def test_signal_trim_distance_if_run_more(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        user_activity = UserActivity.objects.create(user=self.user1, source='manual', distance_km=15,
                                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                                    start_time=self.trigger_time + timedelta(seconds=1),
                                                    end_time=self.trigger_time + timedelta(seconds=6240))

        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertEqual(event_result.distance, registration.distance.distance_km)
        self.assertNotEqual(event_result.distance, user_activity.distance_km)

    def test_signal_not_verified_results_if_manual(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                         notes="Test registration notes", status='confirmed')

        UserActivity.objects.create(user=self.user1, source='manual', distance_km=15,
                                                    time_duration=timedelta(seconds=6240), event_time_trimmed=timedelta(seconds=3240),
                                                    start_time=self.trigger_time + timedelta(seconds=1),
                                                    end_time=self.trigger_time + timedelta(seconds=6240))

        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertEqual(event_result.verification_status, 'pending')

    # STRAVA

    def test_strava_signal_create_event_result_if_in_time_window_and_registered(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                                        notes="Test registration notes", status='confirmed')
        StravaActivity.objects.create(strava_account=self.strava_account, activity_id=55555,
                                      start_date=self.strava_activity_start_date,
                                      distance=15, moving_time=6240, elapsed_time=3240, type='Run')
        user_activity = UserActivity.objects.filter(user=self.strava_account.user).first()
        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertEqual(event_result.user_activity, user_activity)

    def test_strava_signal_not_create_event_result_if_started_before_time_window(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                                        notes="Test registration notes", status='confirmed')
        StravaActivity.objects.create(strava_account=self.strava_account, activity_id=55555,
                                      start_date=self.trigger_time - timedelta(seconds=1),
                                      distance=15, moving_time=6240, elapsed_time=3240, type='Run')
        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertIsNone(event_result)

    def test_strava_signal_not_create_event_result_if_ended_after_time_window(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                                        notes="Test registration notes", status='confirmed')
        StravaActivity.objects.create(strava_account=self.strava_account, activity_id=55555,
                                      start_date=self.trigger_time + timedelta(seconds=999999),
                                      distance=15, moving_time=6240, elapsed_time=3240, type='Run')
        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertIsNone(event_result)

    def test_strava_signal_not_create_event_result_if_distance_to_short(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                                        notes="Test registration notes", status='confirmed')
        StravaActivity.objects.create(strava_account=self.strava_account, activity_id=55555,
                                      start_date=self.trigger_time + timedelta(seconds=1),
                                      distance=2, moving_time=6240, elapsed_time=3240, type='Run')
        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertIsNone(event_result)

    def test_strava_signal_trim_distance_if_run_more(self):
        registration = EventRegistration.objects.create(user=self.user1, event=self.event1, distance=self.distance_5k,
                                                        notes="Test registration notes", status='confirmed')

        StravaActivity.objects.create(strava_account=self.strava_account, activity_id=55555,
                                      start_date=self.strava_activity_start_date,
                                      distance=500, moving_time=6240, elapsed_time=3240, type='Run')

        user_activity = UserActivity.objects.filter(user=self.strava_account.user).first()
        event_result = EventResult.objects.filter(registration=registration).first()
        self.assertEqual(event_result.distance, registration.distance.distance_km)
        self.assertNotEqual(event_result.distance, user_activity.distance_km)


"""
Comprehensive test suite for MysteryRun Django application.

This module contains test cases for models, forms, views, and signals
in the mystery running events application.
"""

import os
import tempfile
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch, Mock, MagicMock
from io import BytesIO

from django.test import TestCase, TransactionTestCase, Client
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.contrib.auth.models import Group
from django.test.utils import override_settings
from PIL import Image

from apps.runs.models import (
    Distance, Event, EventRegistration, UserActivity,
    EventResult, StravaActivity
)
from apps.runs.forms import (
    EventRegistrationForm, VerificationForm
)
from apps.users.models import CustomUser, StravaAccount


User = get_user_model()


class BaseTestCase(TestCase):
    """Base test case with common setup for MysteryRun tests."""

    def setUp(self):
        """Set up test data used across multiple test cases."""
        # Create test users
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123'
        )

        self.moderator = User.objects.create_user(
            username='moderator',
            email='mod@example.com',
            password='modpass123',
            is_staff=True
        )

        # Create moderator group
        self.moderator_group = Group.objects.create(name='Moderators')
        self.moderator.groups.add(self.moderator_group)

        # Create test distances
        self.distance_5k = Distance.objects.create(
            name='5K',
            distance_km=Decimal('5.000')
        )
        self.distance_10k = Distance.objects.create(
            name='10K',
            distance_km=Decimal('10.000')
        )

        # Create test event
        now = timezone.now()
        self.event = Event.objects.create(
            name='Test Mystery Run',
            description='A test mystery running event',
            start_window=now + timedelta(days=1),
            end_window=now + timedelta(days=7),
            trigger_time=None,  # Not yet triggered
            event_running_window=1,
            is_registration_open=True,
            entry_fee=0
        )
        self.event.distances_available.add(self.distance_5k, self.distance_10k)

        # Create test registration
        self.registration = EventRegistration.objects.create(
            user=self.user,
            event=self.event,
            distance=self.distance_5k,
            status='confirmed'
        )


class DistanceModelTest(TestCase):
    """Test cases for Distance model."""

    def test_distance_creation(self):
        """Test creating a distance instance."""
        distance = Distance.objects.create(
            name='Half Marathon',
            distance_km=Decimal('21.097')
        )
        self.assertEqual(distance.name, 'Half Marathon')
        self.assertEqual(distance.distance_km, Decimal('21.097'))

    def test_distance_str_representation(self):
        """Test string representation of distance."""
        distance = Distance.objects.create(
            name='5K',
            distance_km=Decimal('5.000')
        )
        self.assertEqual(str(distance), '5.0')

    def test_distance_ordering(self):
        """Test that distances are ordered by distance_km."""
        d1 = Distance.objects.create(name='10K', distance_km=Decimal('10.000'))
        d2 = Distance.objects.create(name='5K', distance_km=Decimal('5.000'))
        d3 = Distance.objects.create(name='Half', distance_km=Decimal('21.097'))

        distances = list(Distance.objects.all())
        self.assertEqual(distances, [d2, d1, d3])  # 5K, 10K, Half


class EventModelTest(BaseTestCase):
    """Test cases for Event model."""

    def test_event_creation(self):
        """Test creating an event instance."""
        self.assertEqual(self.event.name, 'Test Mystery Run')
        self.assertTrue(self.event.is_registration_open)
        self.assertEqual(self.event.entry_fee, 0)

    def test_event_str_representation(self):
        """Test string representation of event."""
        self.assertEqual(str(self.event), 'Test Mystery Run')

    def test_is_upcoming_property(self):
        """Test is_upcoming property logic."""
        # Event should be upcoming since start_window is in future
        self.assertTrue(self.event.is_upcoming)

        # Make event cancelled
        self.event.is_cancelled = True
        self.event.save()
        self.assertFalse(self.event.is_upcoming)

    def test_is_waiting_property(self):
        """Test is_waiting property logic."""
        # Move event to waiting state (within window but not triggered)
        now = timezone.now()
        self.event.start_window = now - timedelta(hours=1)
        self.event.end_window = now + timedelta(hours=1)
        self.event.trigger_time = None
        self.event.save()

        self.assertTrue(self.event.is_waiting)

    def test_is_running_property(self):
        """Test is_running property logic."""
        # Trigger the event
        now = timezone.now()
        self.event.trigger_time = now - timedelta(hours=1)
        self.event.save()

        self.assertTrue(self.event.is_running)

    def test_is_finished_property(self):
        """Test is_finished property logic."""
        # Set event as finished (triggered and past running window)
        now = timezone.now()
        self.event.trigger_time = now - timedelta(days=2)
        self.event.event_running_window = 1
        self.event.save()

        self.assertTrue(self.event.is_finished)

    def test_status_property(self):
        """Test status property returns correct status."""
        # Test upcoming status
        self.assertEqual(self.event.status, 'upcoming')

        # Test waiting status
        now = timezone.now()
        self.event.start_window = now - timedelta(hours=1)
        self.event.end_window = now + timedelta(hours=1)
        self.event.save()
        self.assertEqual(self.event.status, 'waiting')

        # Test running status
        self.event.trigger_time = now - timedelta(minutes=30)
        self.event.save()
        self.assertEqual(self.event.status, 'running')

    def test_get_registered_count(self):
        """Test get_registered_count method."""
        # Should have 1 registration from setup
        self.assertEqual(self.event.get_registered_count(), 1)

        # Add another registration
        user2 = User.objects.create_user(
            username='user2',
            email='user2@example.com',
            password='pass123'
        )
        EventRegistration.objects.create(
            user=user2,
            event=self.event,
            distance=self.distance_10k,
            status='confirmed'
        )

        self.assertEqual(self.event.get_registered_count(), 2)


class EventRegistrationModelTest(BaseTestCase):
    """Test cases for EventRegistration model."""

    def test_registration_creation(self):
        """Test creating a registration instance."""
        self.assertEqual(self.registration.user, self.user)
        self.assertEqual(self.registration.event, self.event)
        self.assertEqual(self.registration.distance, self.distance_5k)
        self.assertEqual(self.registration.status, 'confirmed')

    def test_registration_str_representation(self):
        """Test string representation of registration."""
        expected = f"{self.user.email} - {self.distance_5k}"
        self.assertEqual(str(self.registration), expected)

    def test_unique_together_constraint(self):
        """Test that user cannot register twice for same event."""
        with self.assertRaises(IntegrityError):
            EventRegistration.objects.create(
                user=self.user,
                event=self.event,
                distance=self.distance_10k,
                status='confirmed'
            )

    def test_confirm_registration(self):
        """Test confirm_registration method."""
        # Create pending registration
        pending_reg = EventRegistration.objects.create(
            user=User.objects.create_user(
                username='pending',
                email='pending@example.com',
                password='pass123'
            ),
            event=self.event,
            distance=self.distance_5k,
            status='pending_payment'
        )

        # Confirm it
        pending_reg.confirm_registration()

        self.assertEqual(pending_reg.status, 'confirmed')
        self.assertIsNotNone(pending_reg.confirmation_date)

    def test_generate_registration_number(self):
        """Test generate_registration_number method."""
        reg_number = self.registration.generate_registration_number()

        # Should be format: distance_code + sequential_number
        # For 5K distance (05) and first registration (001)
        self.assertEqual(reg_number, '05001')
        self.assertEqual(self.registration.registration_number, '05001')

    def test_has_result_property(self):
        """Test has_result property."""
        self.assertFalse(self.registration.has_result)

        # Create a result
        activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),  # 30 minutes
            start_time=timezone.now(),
            end_time=timezone.now() + timedelta(seconds=1800)
        )

        EventResult.objects.create(
            registration=self.registration,
            user_activity=activity,
            net_time_seconds=1800,
            gross_time_seconds=1800,
            distance=5.2
        )

        self.assertTrue(self.registration.has_result)


class UserActivityModelTest(BaseTestCase):
    """Test cases for UserActivity model."""

    def test_activity_creation(self):
        """Test creating a user activity instance."""
        start_time = timezone.now()
        end_time = start_time + timedelta(seconds=1800)

        activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),
            start_time=start_time,
            end_time=end_time,
            notes='Great run!'
        )

        self.assertEqual(activity.user, self.user)
        self.assertEqual(activity.source, 'manual')
        self.assertEqual(activity.distance_km, Decimal('5.2'))
        self.assertEqual(activity.time_duration, timedelta(seconds=1800))
        self.assertEqual(activity.notes, 'Great run!')

    def test_activity_str_representation(self):
        """Test string representation of activity."""
        activity = UserActivity.objects.create(
            user=self.user,
            source='strava',
            distance_km=Decimal('10.5'),
            time_duration=timedelta(seconds=3600),
            start_time=timezone.now(),
            end_time=timezone.now() + timedelta(seconds=3600)
        )

        expected = f"{self.user.email} - strava - 10.5km - 1:00:00"
        self.assertEqual(str(activity), expected)


class EventResultModelTest(BaseTestCase):
    """Test cases for EventResult model."""

    def setUp(self):
        """Set up test data for EventResult tests."""
        super().setUp()

        self.activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),
            start_time=timezone.now(),
            end_time=timezone.now() + timedelta(seconds=1800)
        )

        self.result = EventResult.objects.create(
            registration=self.registration,
            user_activity=self.activity,
            net_time_seconds=1800,  # 30 minutes
            gross_time_seconds=1800,
            distance=5.2
        )

    def test_result_creation(self):
        """Test creating an event result instance."""
        self.assertEqual(self.result.registration, self.registration)
        self.assertEqual(self.result.user_activity, self.activity)
        self.assertEqual(self.result.net_time_seconds, 1800)
        self.assertEqual(self.result.distance, 5.2)
        self.assertEqual(self.result.verification_status, 'pending')

    def test_result_str_representation(self):
        """Test string representation of result."""
        expected = f"{self.user.username} - {self.event.name} - 30m 0s"
        self.assertEqual(str(self.result), expected)

    def test_time_properties(self):
        """Test time-related properties."""
        # Test net_time property
        self.assertEqual(self.result.net_time, timedelta(seconds=1800))

        # Test gross_time property
        self.assertEqual(self.result.gross_time, timedelta(seconds=1800))

    def test_formatted_time_properties(self):
        """Test formatted time string properties."""
        # Test net_time_formatted
        self.assertEqual(self.result.net_time_formatted, "30m 0s")

        # Test with hours
        self.result.net_time_seconds = 3661  # 1h 1m 1s
        self.assertEqual(self.result.net_time_formatted, "1h 1m 1s")

        # Test seconds only
        self.result.net_time_seconds = 45
        self.assertEqual(self.result.net_time_formatted, "45s")

    def test_pace_properties(self):
        """Test pace calculation properties."""
        # Test pace property
        expected_pace_seconds = 1800 / 5.2  # seconds per km
        expected_pace = timedelta(seconds=expected_pace_seconds)
        self.assertEqual(self.result.pace, expected_pace)

        # Test pace_formatted
        # 1800 seconds / 5.2 km ≈ 346 seconds/km ≈ 5:46 min/km
        pace_formatted = self.result.pace_formatted
        self.assertIn(":", pace_formatted)
        self.assertIn("min/km", pace_formatted)

        # Test with zero distance
        self.result.distance = 0
        self.assertEqual(self.result.pace, timedelta(0))
        self.assertEqual(self.result.pace_formatted, "N/A")


class EventRegistrationFormTest(BaseTestCase):
    """Test cases for EventRegistrationForm."""

    def test_valid_form(self):
        """Test form with valid data."""
        form_data = {
            'distance': self.distance_5k.id,
            'notes': 'Looking forward to this event!',
            'public_participation': True,
            'receive_notifications': True,
            'terms_accepted': True,
            'notifications_enabled': True
        }

        form = EventRegistrationForm(data=form_data)
        self.assertTrue(form.is_valid())

    def test_form_missing_terms_accepted(self):
        """Test form validation when terms not accepted."""
        form_data = {
            'distance': self.distance_5k.id,
            'notes': 'Test notes',
            'public_participation': True,
            'receive_notifications': True,
            'terms_accepted': False,  # Required field
            'notifications_enabled': True
        }

        form = EventRegistrationForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn('terms_accepted', form.errors)


class VerificationFormTest(BaseTestCase):
    """Test cases for VerificationForm."""

    def setUp(self):
        """Set up test data for VerificationForm tests."""
        super().setUp()

        self.activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),
            start_time=timezone.now(),
            end_time=timezone.now() + timedelta(seconds=1800)
        )

        self.result = EventResult.objects.create(
            registration=self.registration,
            user_activity=self.activity,
            net_time_seconds=1800,
            gross_time_seconds=1800,
            distance=5.2
        )

    def test_valid_verification_form(self):
        """Test form with valid verification data."""
        form_data = {
            'verification_status': 'verified',
            'verification_notes': 'Screenshot looks good, time is reasonable.'
        }

        form = VerificationForm(data=form_data, instance=self.result)
        self.assertTrue(form.is_valid())

        # Test saving
        verified_result = form.save()
        self.assertEqual(verified_result.verification_status, 'verified')
        self.assertEqual(verified_result.verification_notes, 'Screenshot looks good, time is reasonable.')


class HomeViewTest(BaseTestCase):
    """Test cases for home view."""

    def test_home_view_get(self):
        """Test GET request to home view."""
        response = self.client.get(reverse('runs:event_list'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Test Mystery Run')

    def test_home_view_with_registered_user(self):
        """Test home view when user is registered for next event."""
        self.client.login(username='testuser', password='testpass123')
        response = self.client.get(reverse('runs:event_list'), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['user_registered_events'])


class EventDetailViewTest(BaseTestCase):
    """Test cases for event detail view."""

    def test_event_detail_view(self):
        """Test event detail view."""
        url = reverse('runs:event_detail', kwargs={'event_id': self.event.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.event.name)
        self.assertContains(response, self.event.description)

    def test_event_detail_with_authenticated_user(self):
        """Test event detail view with authenticated user."""
        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:event_detail', kwargs={'event_id': self.event.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['user_registered'])


class EventRegistrationViewTest(BaseTestCase):
    """Test cases for event registration view."""

    def setUp(self):
        """Set up test data for registration tests."""
        super().setUp()
        # Create a new event to register for (user already registered for self.event)
        self.new_event = Event.objects.create(
            name='New Test Event',
            description='Another test event',
            start_window=timezone.now() + timedelta(days=1),
            end_window=timezone.now() + timedelta(days=7),
            is_registration_open=True,
            entry_fee=0
        )
        self.new_event.distances_available.add(self.distance_5k)

    def test_registration_view_get(self):
        """Test GET request to registration view."""
        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:event_registration', kwargs={'event_id': self.new_event.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.new_event.name)

    def test_registration_view_post_valid(self):
        """Test POST request with valid registration data."""
        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:event_registration', kwargs={'event_id': self.new_event.id})

        form_data = {
            'distance': self.distance_5k.id,
            'notes': 'Excited to participate!',
            'public_participation': True,
            'receive_notifications': True,
            'terms_accepted': True,
            'notifications_enabled': True
        }

        response = self.client.post(url, data=form_data)

        # Should redirect after successful registration
        self.assertEqual(response.status_code, 302)

        # Check that registration was created
        registration = EventRegistration.objects.filter(
            user=self.user,
            event=self.new_event
        ).first()

        self.assertIsNotNone(registration)
        self.assertEqual(registration.status, 'confirmed')

    def test_registration_view_already_registered(self):
        """Test registration view when user already registered."""
        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:event_registration', kwargs={'event_id': self.event.id})
        response = self.client.get(url)

        # Should redirect with message
        self.assertEqual(response.status_code, 302)

    def test_registration_view_closed(self):
        """Test registration view when registration is closed."""
        self.new_event.is_registration_open = False
        self.new_event.save()

        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:event_registration', kwargs={'event_id': self.new_event.id})
        response = self.client.get(url)

        # Should redirect with warning message
        self.assertEqual(response.status_code, 302)


class UserEventsViewTest(BaseTestCase):
    """Test cases for user events view."""

    def test_user_events_view_authenticated(self):
        """Test user events view with authenticated user."""
        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:user_events')
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.event.name)

    def test_user_events_view_unauthenticated(self):
        """Test user events view redirects unauthenticated users."""
        url = reverse('runs:user_events')
        response = self.client.get(url)

        # Should redirect to login
        self.assertEqual(response.status_code, 302)


class VerificationDashboardTest(BaseTestCase):
    """Test cases for verification dashboard."""

    def setUp(self):
        """Set up test data for verification tests."""
        super().setUp()

        # Create test result to verify
        self.activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),
            start_time=timezone.now(),
            end_time=timezone.now() + timedelta(seconds=1800)
        )

        self.result = EventResult.objects.create(
            registration=self.registration,
            user_activity=self.activity,
            net_time_seconds=1800,
            gross_time_seconds=1800,
            distance=5.2,
            verification_status='pending'
        )

    def test_verification_dashboard_as_moderator(self):
        """Test verification dashboard access as moderator."""
        self.client.login(username='moderator', password='modpass123')
        url = reverse('runs:verification_dashboard')
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'pending')

    def test_verification_dashboard_as_regular_user(self):
        """Test verification dashboard access denied for regular users."""
        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:verification_dashboard')
        response = self.client.get(url)

        # Should be forbidden or redirect
        self.assertIn(response.status_code, [302, 403])

    def test_verify_result_view(self):
        """Test individual result verification view."""
        self.client.login(username='moderator', password='modpass123')
        url = reverse('runs:verify_result', kwargs={'result_id': self.result.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.user.username)
        self.assertContains(response, 'pending')

    def test_verify_result_post(self):
        """Test POST request to verify result."""
        self.client.login(username='moderator', password='modpass123')
        url = reverse('runs:verify_result', kwargs={'result_id': self.result.id})

        form_data = {
            'verification_status': 'verified',
            'verification_notes': 'Looks good!'
        }

        response = self.client.post(url, data=form_data)

        # Should redirect
        self.assertEqual(response.status_code, 302)

        # Check that result was updated
        self.result.refresh_from_db()
        self.assertEqual(self.result.verification_status, 'verified')
        self.assertEqual(self.result.verification_notes, 'Looks good!')
        self.assertEqual(self.result.verified_by, self.moderator)


class SignalTest(TransactionTestCase):
    """Test cases for Django signals."""

    def setUp(self):
        """Set up test data for signal tests."""
        self.user = User.objects.create_user(
            username='signaluser',
            email='signal@example.com',
            password='testpass123'
        )

        # Create Strava account
        self.strava_account = StravaAccount.objects.create(
            user=self.user,
            athlete_id=12345,
            access_token='test_token',
            refresh_token='refresh_token',
            token_expires_at=timezone.now() + timedelta(hours=6)
        )

        # Create distance and event
        self.distance_5k = Distance.objects.create(
            name='5K',
            distance_km=Decimal('5.000')
        )

        now = timezone.now()
        self.event = Event.objects.create(
            name='Signal Test Event',
            start_window=now - timedelta(days=1),
            end_window=now + timedelta(days=1),
            trigger_time=now - timedelta(hours=2),  # Event is running
            event_running_window=1,
            is_registration_open=True
        )
        self.event.distances_available.add(self.distance_5k)

        # Create registration
        self.registration = EventRegistration.objects.create(
            user=self.user,
            event=self.event,
            distance=self.distance_5k,
            status='confirmed'
        )

    def test_strava_activity_creates_user_activity(self):
        """Test that creating StravaActivity triggers UserActivity creation."""
        # Create Strava activity

        StravaActivity.objects.create(
            strava_account=self.strava_account,
            activity_id=123456,
            name='Morning Run',
            type='Run',
            start_date='2025-07-02T12:30:00Z',
            distance=5200.0,  # 5.2 km in meters
            moving_time=1800,  # 30 minutes
            elapsed_time=1900
        )

        # Check that UserActivity was created
        user_activities = UserActivity.objects.filter(
            user=self.user,
            source='strava'
        )

        self.assertEqual(user_activities.count(), 1)

        user_activity = user_activities.first()
        self.assertEqual(user_activity.distance_km, 5200.0)
        self.assertEqual(user_activity.time_duration, timedelta(seconds=1800))

    def test_user_activity_creates_event_result(self):
        """Test that UserActivity creates EventResult when matching event window."""
        # Create UserActivity within event window
        activity_start = self.event.trigger_time + timedelta(minutes=30)
        activity_end = activity_start + timedelta(seconds=1800)

        user_activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),
            event_time_trimmed=timedelta(seconds=1800),
            start_time=activity_start,
            end_time=activity_end
        )

        # Check that EventResult was created
        event_results = EventResult.objects.filter(
            registration=self.registration,
            user_activity=user_activity
        )

        self.assertEqual(event_results.count(), 1)

        result = event_results.first()
        self.assertEqual(result.distance, self.distance_5k.distance_km)
        self.assertEqual(result.net_time_seconds, 1800)
        self.assertEqual(result.verification_status, 'pending')

    def test_strava_activity_gets_auto_verified(self):
        """Test that Strava activities get automatically verified."""
        # Create UserActivity from Strava
        activity_start = self.event.trigger_time + timedelta(minutes=30)
        activity_end = activity_start + timedelta(seconds=1800)

        user_activity = UserActivity.objects.create(
            user=self.user,
            source='strava',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),
            event_time_trimmed=timedelta(seconds=1800),
            start_time=activity_start,
            end_time=activity_end
        )

        # Check that EventResult was created with verified status
        event_results = EventResult.objects.filter(
            registration=self.registration,
            user_activity=user_activity
        )

        self.assertEqual(event_results.count(), 1)

        result = event_results.first()
        self.assertIn(result.verification_status, 'verified')

    def test_user_activity_no_result_if_distance_too_short(self):
        """Test that no EventResult is created if activity distance is too short."""
        # Create UserActivity with distance shorter than registered distance
        activity_start = self.event.trigger_time + timedelta(minutes=30)
        activity_end = activity_start + timedelta(seconds=1800)

        user_activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('3.0'),  # Less than 5K requirement
            time_duration=timedelta(seconds=1800),
            event_time_trimmed=timedelta(seconds=1800),
            start_time=activity_start,
            end_time=activity_end
        )

        # Check that no EventResult was created
        event_results = EventResult.objects.filter(
            registration=self.registration,
            user_activity=user_activity
        )

        self.assertEqual(event_results.count(), 0)

    def test_user_activity_no_result_if_outside_event_window(self):
        """Test that no EventResult is created if activity is outside event window."""
        # Create UserActivity outside event window (before trigger)
        activity_start = self.event.trigger_time - timedelta(hours=1)
        activity_end = activity_start + timedelta(seconds=1800)

        user_activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.2'),
            time_duration=timedelta(seconds=1800),
            event_time_trimmed=timedelta(seconds=1800),
            start_time=activity_start,
            end_time=activity_end
        )

        # Check that no EventResult was created
        event_results = EventResult.objects.filter(
            registration=self.registration,
            user_activity=user_activity
        )

        self.assertEqual(event_results.count(), 0)


class IntegrationTest(BaseTestCase):
    """Integration tests for complete user workflows."""

    def test_complete_event_registration_and_result_submission(self):
        """Test complete workflow from registration to result submission."""
        # Step 1: User registers for event
        self.client.login(username='testuser', password='testpass123')

        # Create new event for testing
        new_event = Event.objects.create(
            name='Integration Test Event',
            description='Test event for integration testing',
            start_window=timezone.now() + timedelta(days=1),
            end_window=timezone.now() + timedelta(days=7),
            trigger_time=timezone.now() - timedelta(hours=1),  # Recently triggered
            event_running_window=1,
            is_registration_open=True,
            entry_fee=0
        )
        new_event.distances_available.add(self.distance_5k)

        # Register for event
        registration_url = reverse('runs:event_registration', kwargs={'event_id': new_event.id})
        registration_data = {
            'distance': self.distance_5k.id,
            'notes': 'Integration test registration',
            'public_participation': True,
            'receive_notifications': True,
            'terms_accepted': True,
            'notifications_enabled': True
        }

        response = self.client.post(registration_url, data=registration_data)
        self.assertEqual(response.status_code, 302)  # Redirect after registration

        # Verify registration was created
        registration = EventRegistration.objects.filter(
            user=self.user,
            event=new_event
        ).first()
        self.assertIsNotNone(registration)
        self.assertEqual(registration.status, 'confirmed')

        # Step 2: User submits result manually
        submit_url = reverse('runs:submit_result', kwargs={'event_id': new_event.id})

        # Create test image for screenshot
        image = Image.new('RGB', (300, 300), color='blue')
        file_obj = BytesIO()
        image.save(file_obj, 'JPEG')
        file_obj.seek(0)

        screenshot_file = SimpleUploadedFile(
            "result.jpg",
            file_obj.getvalue(),
            content_type="image/jpeg"
        )

        submit_data = {
            'timezone': 'UTC',
            'start_date': (timezone.now() - timedelta(hours=1)).strftime('%Y-%m-%d'),
            'start_time': (timezone.now() - timedelta(hours=1)).strftime('%H:%M:%S'),
            'end_date': (timezone.now() - timedelta(minutes=30)).strftime('%Y-%m-%d'),
            'end_time': (timezone.now() - timedelta(minutes=30)).strftime('%H:%M:%S'),
            'distance': '5.2',
            'event_time_trimmed': '1800',  # 30 minutes
            'notes': 'Great run!'
        }

        response = self.client.post(
            submit_url,
            data=submit_data,
            files={'screenshot': screenshot_file}
        )

        # Should redirect after successful submission
        self.assertEqual(response.status_code, 302)

        # Step 3: Verify that UserActivity and EventResult were created
        user_activity = UserActivity.objects.filter(
            user=self.user,
            source='manual'
        ).order_by('-created_at').first()

        self.assertIsNotNone(user_activity)
        self.assertEqual(user_activity.distance_km, Decimal('5.2'))

        # Check if EventResult was created through signals
        event_result = EventResult.objects.filter(
            registration=registration
        ).first()

        # Note: EventResult creation depends on signal processing
        # and timing within event window
        if event_result:
            self.assertEqual(event_result.verification_status, 'pending')
            self.assertEqual(event_result.distance, Decimal('5.0'))

    def test_moderator_verification_workflow(self):
        """Test complete moderator verification workflow."""
        # Setup: Create result that needs verification
        activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.1'),
            time_duration=timedelta(seconds=1800),
            start_time=timezone.now() - timedelta(hours=1),
            end_time=timezone.now() - timedelta(minutes=30)
        )

        result = EventResult.objects.create(
            registration=self.registration,
            user_activity=activity,
            net_time_seconds=1800,
            gross_time_seconds=1800,
            distance=5.1,
            verification_status='pending'
        )

        # Step 1: Moderator accesses verification dashboard
        self.client.login(username='moderator', password='modpass123')
        dashboard_url = reverse('runs:verification_dashboard')
        response = self.client.get(dashboard_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'pending')

        # Step 2: Moderator verifies the result
        verify_url = reverse('runs:verify_result', kwargs={'result_id': result.id})
        verify_data = {
            'verification_status': 'verified',
            'verification_notes': 'Screenshot and time look reasonable.'
        }

        response = self.client.post(verify_url, data=verify_data)
        self.assertEqual(response.status_code, 302)  # Redirect after verification

        # Step 3: Verify that result was updated
        result.refresh_from_db()
        self.assertEqual(result.verification_status, 'verified')
        self.assertEqual(result.verification_notes, 'Screenshot and time look reasonable.')
        self.assertEqual(result.verified_by, self.moderator)


class EdgeCaseTest(BaseTestCase):
    """Test cases for edge cases and error conditions."""

    def test_event_registration_with_paid_event(self):
        """Test registration for paid event requires payment."""
        # Create paid event
        paid_event = Event.objects.create(
            name='Paid Event',
            start_window=timezone.now() + timedelta(days=1),
            end_window=timezone.now() + timedelta(days=7),
            is_registration_open=True,
            entry_fee=50  # $50 entry fee
        )
        paid_event.distances_available.add(self.distance_5k)

        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:event_registration', kwargs={'event_id': paid_event.id})

        form_data = {
            'distance': self.distance_5k.id,
            'notes': 'Paid event test',
            'public_participation': True,
            'receive_notifications': True,
            'terms_accepted': True,
            'notifications_enabled': True
        }

        response = self.client.post(url, data=form_data)

        # Should redirect to payment page
        self.assertEqual(response.status_code, 302)

        # Check registration status
        registration = EventRegistration.objects.filter(
            user=self.user,
            event=paid_event
        ).first()

        self.assertIsNotNone(registration)
        self.assertEqual(registration.status, 'pending_payment')

    def test_result_submission_outside_submission_window(self):
        """Test that result submission is blocked outside submission window."""
        # Create finished event
        finished_event = Event.objects.create(
            name='Finished Event',
            start_window=timezone.now() - timedelta(days=10),
            end_window=timezone.now() - timedelta(days=8),
            trigger_time=timezone.now() - timedelta(days=9),
            event_running_window=1,
            result_submission_window=1,  # 1 day after event ends
            is_registration_open=False
        )
        finished_event.distances_available.add(self.distance_5k)

        # Create registration for finished event
        finished_registration = EventRegistration.objects.create(
            user=self.user,
            event=finished_event,
            distance=self.distance_5k,
            status='confirmed'
        )

        self.client.login(username='testuser', password='testpass123')
        url = reverse('runs:submit_result', kwargs={'event_id': finished_event.id})

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'runs/event_result_error.html')


    def test_duplicate_strava_activity_handling(self):
        """Test handling of duplicate Strava activity IDs."""
        strava_account = StravaAccount.objects.create(
            user=self.user,
            athlete_id=12345,
            access_token='test_token',
            refresh_token='refresh_token',
            token_expires_at=timezone.now() + timedelta(hours=6)
        )

        # Create first activity
        activity1 = StravaActivity.objects.create(
            strava_account=strava_account,
            activity_id=123456,
            name='First Activity',
            type='Run',
            start_date=timezone.now(),
            distance=5000,
            moving_time=1500,
            elapsed_time=1600
        )

        # Try to create duplicate
        with self.assertRaises(IntegrityError):
            StravaActivity.objects.create(
                strava_account=strava_account,
                activity_id=123456,  # Same ID
                name='Duplicate Activity',
                type='Run',
                start_date=timezone.now(),
                distance=5000,
                moving_time=1500,
                elapsed_time=1600
            )

    def test_permission_denied_for_non_moderators(self):
        """Test that non-moderators get permission denied for verification views."""
        self.client.login(username='testuser', password='testpass123')

        # Try to access verification dashboard
        dashboard_url = reverse('runs:verification_dashboard')
        response = self.client.get(dashboard_url)

        # Should redirect to permission denied page or login
        self.assertIn(response.status_code, [302, 403])

        # Try to access individual verification
        activity = UserActivity.objects.create(
            user=self.user,
            source='manual',
            distance_km=Decimal('5.0'),
            time_duration=timedelta(seconds=1800),
            start_time=timezone.now(),
            end_time=timezone.now() + timedelta(seconds=1800)
        )

        result = EventResult.objects.create(
            registration=self.registration,
            user_activity=activity,
            net_time_seconds=1800,
            gross_time_seconds=1800,
            distance=5.0
        )

        verify_url = reverse('runs:verify_result', kwargs={'result_id': result.id})
        response = self.client.get(verify_url)

        self.assertIn(response.status_code, [302, 403])


class RealNotificationSendingTest(TestCase):
    """Send test real Notification"""

    def setUp(self):
        """Set up test data used across multiple test cases."""
        # Create test users
        self.user = User.objects.create_user(
            username='testuser',
            email='iurii.zozulynskyi@gmail.com',
            password='testpass123'
        )

        notification_settings = self.user.notification_settings
        notification_settings.telegram_chat_id = '486767090'
        notification_settings.telegram_enabled = True

        notification_settings.phone_number = '+48515635001'
        notification_settings.whatsapp_enabled = True

        notification_settings.save()

        # Create test distances
        self.distance_5k = Distance.objects.create(
            name='5K',
            distance_km=Decimal('5.000')
        )
        # Create test event
        now = timezone.now()
        self.event = Event.objects.create(
            name='Test Mystery Run',
            description='A test mystery running event',
            start_window=now + timedelta(days=1),
            end_window=now + timedelta(days=7),
            trigger_time=None,  # Not yet triggered
            event_running_window=1,
            is_registration_open=True,
            entry_fee=0
        )
        self.event.distances_available.add(self.distance_5k)

        # Create test registration
        self.registration = EventRegistration.objects.create(
            user=self.user,
            event=self.event,
            distance=self.distance_5k,
            status='confirmed'
        )

    def test_notify_tg_race_start(self):
        from apps.notifications.services import notification_service

        context = notification_service._prepare_race_context(event=self.event)
        notification_sett = self.user.notification_settings

        notification_service._send_telegram_race_start_notification(
            settings=notification_sett,
            context=context,
            registration=self.registration
        )

    def test_notify_whatsapp_race_start(self):
        from apps.notifications.services import notification_service

        context = notification_service._prepare_race_context(event=self.event)
        notification_sett = self.user.notification_settings

        notification_service._send_whatsapp_race_start_notification(
            settings=notification_sett,
            context=context,
            registration=self.registration
        )

    from django.test import override_settings
    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend')
    def test_notify_email_race_start(self):
        from apps.notifications.services import notification_service

        context = notification_service._prepare_race_context(event=self.event)

        notification_service._send_email_race_start_notification(
            user=self.user,
            context=context,
            registration=self.registration
        )
