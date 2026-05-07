from datetime import date, timedelta, datetime
from unittest.mock import patch, MagicMock

from django.test import TestCase, RequestFactory
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.utils import timezone
from django_countries import countries
from django_countries.fields import CountryField
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.messages import get_messages

from apps.users.models import CustomUser, StravaAccount

User = get_user_model()

class CustomUserModelTest(TestCase):
    """Test cases for CustomUser model"""

    def setUp(self):
        """Set up test data"""
        self.user_data = {
            'username': 'testuser',
            'email': 'test@example.com',
            'password': 'testpass123',
            'date_of_birth': date(1990, 1, 1),
            'gender': 'M',
            'country': 'US',
        }

    def test_create_user_with_required_fields_only(self):
        """Test creating user with only required fields"""
        user = User.objects.create_user(
            username='minimal',
            email='minimal@example.com',
            password='testpass123'
        )
        self.assertEqual(user.username, 'minimal')
        self.assertEqual(user.email, 'minimal@example.com')
        self.assertIsNone(user.date_of_birth)
        self.assertIsNone(user.gender)
        self.assertFalse(user.country)
        self.assertFalse(user.is_moderator)
        self.assertTrue(user.check_password('testpass123'))

    def test_create_user_with_all_fields(self):
        """Test creating user with all fields"""
        user = User.objects.create_user(**self.user_data)

        self.assertEqual(user.username, 'testuser')
        self.assertEqual(user.email, 'test@example.com')
        self.assertEqual(user.date_of_birth, date(1990, 1, 1))
        self.assertEqual(user.gender, 'M')
        self.assertEqual(user.country, 'US')
        self.assertFalse(user.is_moderator)

    def test_create_superuser(self):
        """Test creating superuser"""
        user = User.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='adminpass123'
        )
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)

    def test_user_str_representation(self):
        """Test __str__ method returns email"""
        user = User.objects.create_user(**self.user_data)
        self.assertEqual(str(user), 'test@example.com')

    def test_user_str_representation_without_email(self):
        """Test __str__ method when email is empty"""
        user = User.objects.create_user(
            username='noemail',
            password='testpass123'
        )
        self.assertEqual(str(user), '')

    def test_gender_choices(self):
        """Test all gender choices are valid"""
        gender_choices = ['M', 'W', 'O', 'P']

        for choice in gender_choices:
            user = User.objects.create_user(
                username=f'user_{choice}',
                email=f'user_{choice}@example.com',
                password='testpass123',
                gender=choice
            )
            self.assertEqual(user.gender, choice)

    def test_invalid_gender_choice(self):
        """Test that invalid gender choice raises ValidationError"""
        user = User(
            username='invalid_gender',
            email='invalid@example.com',
            gender='X'  # Invalid choice
        )
        with self.assertRaises(ValidationError):
            user.full_clean()

    def test_country_field_valid_country(self):
        """Test country field accepts valid country codes"""
        valid_countries = ['US', 'GB', 'DE', 'FR', 'UA']

        for country_code in valid_countries:
            user = User.objects.create_user(
                username=f'user_{country_code}',
                email=f'user_{country_code}@example.com',
                password='testpass123',
                country=country_code
            )
            self.assertEqual(user.country, country_code)

    def test_country_field_invalid_country(self):
        """Test country field with invalid country code"""
        user = User(
            username='invalid_country',
            email='invalid@example.com',
            country='XX'  # Invalid country code
        )
        with self.assertRaises(ValidationError):
            user.full_clean()

    def test_date_of_birth_field(self):
        """Test date_of_birth field"""
        # Test with valid date
        user = User.objects.create_user(
            username='datetest',
            email='datetest@example.com',
            password='testpass123',
            date_of_birth=date(1985, 6, 15)
        )
        self.assertEqual(user.date_of_birth, date(1985, 6, 15))

    def test_date_of_birth_future_date(self):
        """Test date_of_birth with future date (should be allowed by model)"""
        future_date = date.today() + timedelta(days=1)
        user = User.objects.create_user(
            username='futuredate',
            email='futuredate@example.com',
            password='testpass123',
            date_of_birth=future_date
        )
        self.assertEqual(user.date_of_birth, future_date)

    def test_is_moderator_default_false(self):
        """Test is_moderator field defaults to False"""
        user = User.objects.create_user(**self.user_data)
        self.assertFalse(user.is_moderator)

    def test_is_moderator_can_be_set_true(self):
        """Test is_moderator can be set to True"""
        user = User.objects.create_user(**self.user_data)
        user.is_moderator = True
        user.save()

        user.refresh_from_db()
        self.assertTrue(user.is_moderator)

    def test_unique_username(self):
        """Test username uniqueness"""
        User.objects.create_user(**self.user_data)

        with self.assertRaises(IntegrityError):
            User.objects.create_user(
                username='testuser',  # Same username
                email='different@example.com',
                password='testpass123'
            )

    def test_unique_email(self):
        """Test email uniqueness (if enforced by Django's AbstractUser)"""
        User.objects.create_user(**self.user_data)

        # Note: Django's AbstractUser doesn't enforce email uniqueness by default
        # This test might need adjustment based on your actual implementation
        user2 = User.objects.create_user(
            username='testuser2',
            email='test@example.com',  # Same email
            password='testpass123'
        )
        # This should succeed unless you've added unique=True to email field
        self.assertEqual(user2.email, 'test@example.com')

    def test_model_meta_verbose_names(self):
        """Test model meta verbose names"""
        self.assertEqual(User._meta.verbose_name, 'User')
        self.assertEqual(User._meta.verbose_name_plural, 'Users')

    def test_fields_can_be_blank(self):
        """Test that optional fields can be blank"""
        user = User.objects.create_user(
            username='blankfields',
            email='blank@example.com',
            password='testpass123',
            date_of_birth=None,
            gender=None,
            country=None
        )

        self.assertIsNone(user.date_of_birth)
        self.assertIsNone(user.gender)
        self.assertFalse(user.country)


class StravaAccountModelTest(TestCase):
    """Test cases for StravaAccount model"""

    def setUp(self):
        """Set up test data"""
        self.user = User.objects.create_user(
            username='stravauser',
            email='strava@example.com',
            password='testpass123'
        )

        self.strava_data = {
            'user': self.user,
            'athlete_id': 12345678,
            'access_token': 'access_token_12345',
            'refresh_token': 'refresh_token_12345',
            'token_expires_at': timezone.now() + timedelta(hours=6)
        }

    def test_create_strava_account(self):
        """Test creating StravaAccount"""
        strava_account = StravaAccount.objects.create(**self.strava_data)

        self.assertEqual(strava_account.user, self.user)
        self.assertEqual(strava_account.athlete_id, 12345678)
        self.assertEqual(strava_account.access_token, 'access_token_12345')
        self.assertEqual(strava_account.refresh_token, 'refresh_token_12345')
        self.assertIsNotNone(strava_account.token_expires_at)

    def test_strava_account_str_representation(self):
        """Test __str__ method"""
        strava_account = StravaAccount.objects.create(**self.strava_data)
        expected_str = f"Strava Account: 12345678 - {self.user.username}"
        self.assertEqual(str(strava_account), expected_str)

    def test_one_to_one_relationship_with_user(self):
        """Test one-to-one relationship with CustomUser"""
        strava_account = StravaAccount.objects.create(**self.strava_data)

        # Test forward relationship
        self.assertEqual(strava_account.user, self.user)

        # Test reverse relationship
        self.assertEqual(self.user.stravaaccount, strava_account)

    def test_unique_athlete_id(self):
        """Test athlete_id uniqueness"""
        StravaAccount.objects.create(**self.strava_data)

        # Create another user
        user2 = User.objects.create_user(
            username='stravauser2',
            email='strava2@example.com',
            password='testpass123'
        )

        # Try to create another StravaAccount with same athlete_id
        with self.assertRaises(IntegrityError):
            StravaAccount.objects.create(
                user=user2,
                athlete_id=12345678,  # Same athlete_id
                access_token='different_token',
                refresh_token='different_refresh',
                token_expires_at=timezone.now() + timedelta(hours=6)
            )

    def test_user_can_have_only_one_strava_account(self):
        """Test that user can have only one StravaAccount (OneToOne relationship)"""
        StravaAccount.objects.create(**self.strava_data)

        # Try to create another StravaAccount for the same user
        with self.assertRaises(IntegrityError):
            StravaAccount.objects.create(
                user=self.user,  # Same user
                athlete_id=87654321,
                access_token='different_token',
                refresh_token='different_refresh',
                token_expires_at=timezone.now() + timedelta(hours=6)
            )

    def test_cascade_delete_on_user_deletion(self):
        """Test that StravaAccount is deleted when user is deleted"""
        strava_account = StravaAccount.objects.create(**self.strava_data)
        strava_account_id = strava_account.id

        # Delete the user
        self.user.delete()

        # StravaAccount should also be deleted
        with self.assertRaises(StravaAccount.DoesNotExist):
            StravaAccount.objects.get(id=strava_account_id)

    def test_token_expires_at_field(self):
        """Test token_expires_at field"""
        expires_at = timezone.now() + timedelta(hours=6)
        strava_account = StravaAccount.objects.create(
            user=self.user,
            athlete_id=12345678,
            access_token='test_token',
            refresh_token='test_refresh',
            token_expires_at=expires_at
        )

        self.assertEqual(strava_account.token_expires_at, expires_at)

    def test_access_token_max_length(self):
        """Test access_token field max length"""
        long_token = 'a' * 255  # Max length
        strava_account = StravaAccount.objects.create(
            user=self.user,
            athlete_id=12345678,
            access_token=long_token,
            refresh_token='test_refresh',
            token_expires_at=timezone.now() + timedelta(hours=6)
        )
        self.assertEqual(len(strava_account.access_token), 255)

    def test_refresh_token_max_length(self):
        """Test refresh_token field max length"""
        long_token = 'b' * 255  # Max length
        strava_account = StravaAccount.objects.create(
            user=self.user,
            athlete_id=12345678,
            access_token='test_access',
            refresh_token=long_token,
            token_expires_at=timezone.now() + timedelta(hours=6)
        )
        self.assertEqual(len(strava_account.refresh_token), 255)

    def test_athlete_id_is_integer(self):
        """Test that athlete_id accepts integer values"""
        strava_account = StravaAccount.objects.create(
            user=self.user,
            athlete_id=999999999,  # Large integer
            access_token='test_access',
            refresh_token='test_refresh',
            token_expires_at=timezone.now() + timedelta(hours=6)
        )
        self.assertEqual(strava_account.athlete_id, 999999999)
        self.assertIsInstance(strava_account.athlete_id, int)


class ModelIntegrationTest(TestCase):
    """Integration tests for both models"""

    def test_user_with_strava_account_full_flow(self):
        """Test complete flow of creating user and connecting Strava account"""
        # Create user
        user = User.objects.create_user(
            username='integration_test',
            email='integration@example.com',
            password='testpass123',
            date_of_birth=date(1992, 5, 10),
            gender='W',
            country='GB'
        )

        # Connect Strava account
        strava_account = StravaAccount.objects.create(
            user=user,
            athlete_id=11111111,
            access_token='integration_access_token',
            refresh_token='integration_refresh_token',
            token_expires_at=timezone.now() + timedelta(hours=6)
        )

        # Verify relationships
        self.assertEqual(user.stravaaccount, strava_account)
        self.assertEqual(strava_account.user, user)

        # Verify user data
        self.assertEqual(user.gender, 'W')
        self.assertEqual(user.country, 'GB')
        self.assertEqual(user.date_of_birth, date(1992, 5, 10))

        # Verify strava data
        self.assertEqual(strava_account.athlete_id, 11111111)
        self.assertIn('integration', strava_account.access_token)

    def test_moderator_user_with_strava(self):
        """Test moderator user with Strava account"""
        user = User.objects.create_user(
            username='moderator',
            email='moderator@example.com',
            password='testpass123',
            is_moderator=True
        )

        StravaAccount.objects.create(
            user=user,
            athlete_id=22222222,
            access_token='moderator_access',
            refresh_token='moderator_refresh',
            token_expires_at=timezone.now() + timedelta(hours=6)
        )

        self.assertTrue(user.is_moderator)
        self.assertEqual(user.stravaaccount.athlete_id, 22222222)


class ProfileViewTestCase(TestCase):
    def setUp(self):
        """Set up test fixtures."""
        self.client = Client()
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123',
            first_name='John',
            last_name='Doe'
        )
        self.profile_url = reverse('profile')  # Adjust URL name as needed

    def login_user(self):
        """Helper method to log in the test user."""
        return self.client.login(username='testuser', password='testpass123')

    def test_profile_view_requires_login(self):
        """Test that profile view requires authentication."""
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_profile_view_get_normal_mode(self):
        """Test GET request in normal (view) mode."""
        self.login_user()
        response = self.client.get(self.profile_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'John')
        self.assertContains(response, 'Doe')
        self.assertFalse(response.context['edit_mode'])

    def test_profile_view_get_edit_mode(self):
        """Test GET request in edit mode."""
        self.login_user()
        response = self.client.get(self.profile_url + '?edit=true')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['edit_mode'])
        self.assertIn('countries', response.context)

    def test_successful_profile_update(self):
        """Test successful profile update with valid data."""
        self.login_user()

        post_data = {
            'first_name': 'Jane',
            'last_name': 'Smith',
            'date_of_birth': '1990-05-15',
            'gender': 'W',
            'country': 'US'
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)

        # Should redirect after successful update
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('profile'))

        # Check that user data was updated
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Jane')
        self.assertEqual(self.user.last_name, 'Smith')
        self.assertEqual(self.user.date_of_birth, date(1990, 5, 15))
        self.assertEqual(self.user.gender, 'W')
        self.assertEqual(self.user.country, 'US')

        # Check success message
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('successfully updated' in str(m) for m in messages))

    def test_first_name_validation_too_long(self):
        """Test first name validation - too long."""
        self.login_user()

        post_data = {
            'first_name': 'A' * 151,  # Too long
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)

        # Should not redirect (stays on same page)
        self.assertEqual(response.status_code, 200)

        # Check error message
        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('too long' in str(m) for m in messages))

        # User data should not be updated
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'John')

    def test_first_name_validation_invalid_characters(self):
        """Test first name validation - invalid characters."""
        self.login_user()

        post_data = {
            'first_name': 'John123',  # Contains numbers
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('should contain only letters' in str(m) for m in messages))

    def test_first_name_validation_valid_characters(self):
        """Test first name validation - valid characters with spaces, hyphens, apostrophes."""
        self.login_user()

        post_data = {
            'first_name': "Mary-Jane O'Connor",  # Valid with hyphen and apostrophe
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 302)  # Should redirect on success

        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Mary-Jane O'Connor")

    def test_last_name_validation_too_long(self):
        """Test last name validation - too long."""
        self.login_user()

        post_data = {
            'last_name': 'B' * 151,
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('too long' in str(m) for m in messages))

    def test_last_name_validation_invalid_characters(self):
        """Test last name validation - invalid characters."""
        self.login_user()

        post_data = {
            'last_name': 'Smith@#$',
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('should contain only letters' in str(m) for m in messages))

    def test_date_of_birth_validation_future_date(self):
        """Test date of birth validation - future date."""
        self.login_user()

        future_date = (datetime.now().date().replace(year=datetime.now().year + 1)).strftime('%Y-%m-%d')
        post_data = {
            'date_of_birth': future_date,
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('cannot be in the future' in str(m) for m in messages))

    def test_date_of_birth_validation_too_old(self):
        """Test date of birth validation - unreasonably old date."""
        self.login_user()

        post_data = {
            'date_of_birth': '1800-01-01',  # Too old
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('valid date of birth' in str(m) for m in messages))

    def test_date_of_birth_validation_invalid_format(self):
        """Test date of birth validation - invalid format."""
        self.login_user()

        post_data = {
            'date_of_birth': '15/05/1990',  # Wrong format
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('YYYY-MM-DD format' in str(m) for m in messages))

    def test_date_of_birth_validation_invalid_date(self):
        """Test date of birth validation - invalid date like Feb 30."""
        self.login_user()

        post_data = {
            'date_of_birth': '1990-02-30',  # Invalid date
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('YYYY-MM-DD format' in str(m) for m in messages))

    def test_gender_validation_invalid_choice(self):
        """Test gender validation - invalid choice."""
        self.login_user()

        post_data = {
            'gender': 'X',  # Not in valid choices
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('valid gender option' in str(m) for m in messages))

    def test_gender_validation_valid_choices(self):
        """Test gender validation - valid choices."""
        self.login_user()

        for gender in ['M', 'W', 'O', 'P']:
            with self.subTest(gender=gender):
                post_data = {'gender': gender}
                response = self.client.post(self.profile_url + '?edit=true', post_data)
                self.assertEqual(response.status_code, 302)  # Should redirect on success

    def test_country_validation_too_long(self):
        """Test country validation - too long."""
        self.login_user()

        post_data = {
            'country': 'A' * 101,  # Too long
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('too long' in str(m) for m in messages))

    def test_multiple_validation_errors(self):
        """Test handling multiple validation errors at once."""
        self.login_user()

        post_data = {
            'first_name': 'A' * 151,  # Too long
            'last_name': 'Smith123',  # Invalid characters
            'date_of_birth': '2030-01-01',  # Future date
            'gender': 'X',  # Invalid choice
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 200)

        messages = list(get_messages(response.wsgi_request))
        message_texts = [str(m) for m in messages]

        # Should have multiple error messages
        self.assertTrue(any('too long' in msg for msg in message_texts))
        self.assertTrue(any('should contain only letters' in msg for msg in message_texts))
        self.assertTrue(any('cannot be in the future' in msg for msg in message_texts))
        self.assertTrue(any('valid gender option' in msg for msg in message_texts))

    def test_empty_fields_are_ignored(self):
        """Test that empty fields don't cause validation errors."""
        self.login_user()

        post_data = {
            'first_name': '',
            'last_name': '',
            'date_of_birth': '',
            'gender': '',
            'country': '',
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 302)  # Should redirect on success

        messages = list(get_messages(response.wsgi_request))
        self.assertTrue(any('successfully updated' in str(m) for m in messages))

    def test_whitespace_trimming(self):
        """Test that whitespace is properly trimmed from input."""
        self.login_user()

        post_data = {
            'first_name': '  Jane  ',
            'last_name': '  Smith  ',
            'country': '  US  ',
        }

        response = self.client.post(self.profile_url + '?edit=true', post_data)
        self.assertEqual(response.status_code, 302)

        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Jane')
        self.assertEqual(self.user.last_name, 'Smith')
        self.assertEqual(self.user.country, 'US')

    @patch('apps.users.views.logger')
    def test_django_validation_error_handling(self, mock_logger):
        """Test handling of Django ValidationError from full_clean()."""
        self.login_user()

        # Mock user.full_clean() to raise ValidationError
        with patch.object(User, 'full_clean') as mock_full_clean:
            mock_full_clean.side_effect = ValidationError({'email': ['This field is required.']})

            post_data = {'first_name': 'Jane'}
            response = self.client.post(self.profile_url + '?edit=true', post_data)

            self.assertEqual(response.status_code, 200)
            mock_logger.warning.assert_called_once()

            messages = list(get_messages(response.wsgi_request))
            self.assertTrue(any('Email:' in str(m) for m in messages))

    @patch('apps.users.views.logger')
    def test_django_validation_error_without_message_dict(self, mock_logger):
        """Test handling of Django ValidationError without message_dict."""
        self.login_user()

        with patch.object(User, 'full_clean') as mock_full_clean:
            mock_full_clean.side_effect = ValidationError('General validation error')

            post_data = {'first_name': 'Jane'}
            response = self.client.post(self.profile_url + '?edit=true', post_data)

            self.assertEqual(response.status_code, 200)
            messages = list(get_messages(response.wsgi_request))
            self.assertTrue(any('Validation error:' in str(m) for m in messages))

    @patch('apps.users.views.logger')
    def test_integrity_error_handling(self, mock_logger):
        """Test handling of database IntegrityError."""
        self.login_user()

        with patch.object(User, 'save') as mock_save:
            mock_save.side_effect = IntegrityError('Database constraint violation')

            post_data = {'first_name': 'Jane'}
            response = self.client.post(self.profile_url + '?edit=true', post_data)

            self.assertEqual(response.status_code, 200)
            mock_logger.error.assert_called_once()

            messages = list(get_messages(response.wsgi_request))
            self.assertTrue(any('database error' in str(m) for m in messages))

    @patch('apps.users.views.logger')
    def test_unexpected_error_handling(self, mock_logger):
        """Test handling of unexpected errors."""
        self.login_user()

        with patch.object(User, 'save') as mock_save:
            mock_save.side_effect = Exception('Unexpected error')

            post_data = {'first_name': 'Jane'}
            response = self.client.post(self.profile_url + '?edit=true', post_data)

            self.assertEqual(response.status_code, 200)
            mock_logger.error.assert_called_once()

            messages = list(get_messages(response.wsgi_request))
            self.assertTrue(any('unexpected error occurred' in str(m) for m in messages))

    def test_post_request_in_normal_mode_ignored(self):
        """Test that POST requests in normal mode (not edit) are ignored."""
        self.login_user()

        post_data = {'first_name': 'Jane'}
        response = self.client.post(self.profile_url, post_data)  # No edit=true

        self.assertEqual(response.status_code, 200)

        # User data should not be updated
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'John')

    def test_context_variables(self):
        """Test that all expected context variables are present."""
        self.login_user()
        response = self.client.get(self.profile_url + '?edit=true')

        self.assertIn('user', response.context)
        self.assertIn('countries', response.context)
        self.assertIn('edit_mode', response.context)
        self.assertIn('form_errors', response.context)

        self.assertEqual(response.context['user'], self.user)
        self.assertTrue(response.context['edit_mode'])
        self.assertIsInstance(response.context['countries'], list)

from allauth.socialaccount.models import SocialAccount, SocialToken, SocialApp
from allauth.socialaccount.signals import (
    social_account_added,
    social_account_updated,
    social_account_removed
)
from allauth.socialaccount import app_settings

from apps.users.signals import (
    create_or_update_strava_account_on_add,
    update_strava_account,
    delete_strava_account_on_remove,
    sync_strava_token_on_update
)

class StravaSignalsTestCase(TestCase):
    def setUp(self):
        """Set up test fixtures."""
        # Create test users
        self.user1 = User.objects.create_user(
            username='user1',
            email='user1@example.com',
            password='testpass123'
        )
        self.user2 = User.objects.create_user(
            username='user2',
            email='user2@example.com',
            password='testpass123'
        )

        # Create Strava social app
        self.strava_app = SocialApp.objects.create(
            provider='strava',
            name='Strava',
            client_id='test_client_id',
            secret='test_secret'
        )

        # Test data for Strava athlete
        self.athlete_id = 12345
        self.access_token = 'test_access_token'
        self.refresh_token = 'test_refresh_token'
        self.expires_at = timezone.now() + timedelta(hours=6)

        self.extra_data = {
            'id': self.athlete_id,
            'username': 'test_athlete',
            'firstname': 'John',
            'lastname': 'Doe'
        }

    def create_social_account(self, user, provider='strava', athlete_id=None, extra_data=None):
        """Helper method to create a SocialAccount."""
        if athlete_id is None:
            athlete_id = self.athlete_id
        if extra_data is None:
            extra_data = {'id': athlete_id}

        return SocialAccount.objects.create(
            user=user,
            provider=provider,
            uid=str(athlete_id),
            extra_data=extra_data
        )

    def create_social_token(self, social_account, token=None, token_secret=None, expires_at=None):
        """Helper method to create a SocialToken."""
        if token is None:
            token = self.access_token
        if token_secret is None:
            token_secret = self.refresh_token
        if expires_at is None:
            expires_at = self.expires_at

        return SocialToken.objects.create(
            app=self.strava_app,
            account=social_account,
            token=token,
            token_secret=token_secret,
            expires_at=expires_at
        )

    def create_mock_sociallogin(self, user, social_account, social_token):
        """Helper method to create a mock sociallogin object."""
        mock_sociallogin = MagicMock()
        mock_sociallogin.user = user
        mock_sociallogin.account = social_account
        mock_sociallogin.token = social_token
        return mock_sociallogin

    def test_create_new_strava_account(self):
        """Test creating a new StravaAccount when social account is added."""
        # Create social account and token
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account)
        mock_sociallogin = self.create_mock_sociallogin(self.user1, social_account, social_token)

        # Trigger the signal
        create_or_update_strava_account_on_add(
            sender=None,
            request=None,
            sociallogin=mock_sociallogin
        )

        # Verify StravaAccount was created
        strava_account = StravaAccount.objects.get(user=self.user1)
        self.assertEqual(strava_account.athlete_id, self.athlete_id)
        self.assertEqual(strava_account.access_token, self.access_token)
        self.assertEqual(strava_account.refresh_token, self.refresh_token)
        self.assertEqual(strava_account.token_expires_at, self.expires_at)

    def test_update_existing_strava_account_same_user(self):
        """Test updating existing StravaAccount for the same user."""
        # Create existing StravaAccount
        existing_strava_account = StravaAccount.objects.create(
            user=self.user1,
            athlete_id=self.athlete_id,
            access_token='old_token',
            refresh_token='old_refresh',
            token_expires_at=timezone.now()
        )

        # Create social account and token with new data
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account)
        mock_sociallogin = self.create_mock_sociallogin(self.user1, social_account, social_token)

        # Trigger the signal
        create_or_update_strava_account_on_add(
            sender=None,
            request=None,
            sociallogin=mock_sociallogin
        )

        # Verify StravaAccount was updated
        existing_strava_account.refresh_from_db()
        self.assertEqual(existing_strava_account.access_token, self.access_token)
        self.assertEqual(existing_strava_account.refresh_token, self.refresh_token)
        self.assertEqual(existing_strava_account.token_expires_at, self.expires_at)

        # Verify only one StravaAccount exists
        self.assertEqual(StravaAccount.objects.count(), 1)

    def test_move_strava_account_to_new_user(self):
        """Test moving StravaAccount from one user to another."""
        # Create existing StravaAccount for user1
        existing_strava_account = StravaAccount.objects.create(
            user=self.user1,
            athlete_id=self.athlete_id,
            access_token='old_token',
            refresh_token='old_refresh',
            token_expires_at=timezone.now()
        )

        # Create social account and token for user2 with same athlete_id
        social_account = self.create_social_account(self.user2, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account)
        mock_sociallogin = self.create_mock_sociallogin(self.user2, social_account, social_token)

        # Trigger the signal
        create_or_update_strava_account_on_add(
            sender=None,
            request=None,
            sociallogin=mock_sociallogin
        )

        # Verify StravaAccount was moved to user2
        existing_strava_account.refresh_from_db()
        self.assertEqual(existing_strava_account.user, self.user2)
        self.assertEqual(existing_strava_account.access_token, self.access_token)
        self.assertEqual(existing_strava_account.refresh_token, self.refresh_token)

        # Verify only one StravaAccount exists
        self.assertEqual(StravaAccount.objects.count(), 1)

    def test_handle_missing_refresh_token(self):
        """Test handling when refresh token is None."""
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account, token_secret=None)
        mock_sociallogin = self.create_mock_sociallogin(self.user1, social_account, social_token)

        create_or_update_strava_account_on_add(
            sender=None,
            request=None,
            sociallogin=mock_sociallogin
        )

        strava_account = StravaAccount.objects.get(user=self.user1)
        self.assertEqual(strava_account.refresh_token, 'test_refresh_token')  # standard token

    def test_handle_missing_expires_at(self):
        """Test handling when expires_at is None."""
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account, expires_at=None)
        mock_sociallogin = self.create_mock_sociallogin(self.user1, social_account, social_token)

        with patch('django.utils.timezone.now') as mock_now:
            mock_now.return_value = timezone.now()
            create_or_update_strava_account_on_add(
                sender=None,
                request=None,
                sociallogin=mock_sociallogin
            )

        strava_account = StravaAccount.objects.get(user=self.user1)
        self.assertIsNotNone(strava_account.token_expires_at)

    def test_ignore_non_strava_provider(self):
        """Test that non-Strava providers are ignored."""
        social_account = self.create_social_account(self.user1, provider='google')
        social_token = self.create_social_token(social_account)
        mock_sociallogin = self.create_mock_sociallogin(self.user1, social_account, social_token)

        create_or_update_strava_account_on_add(
            sender=None,
            request=None,
            sociallogin=mock_sociallogin
        )

        # No StravaAccount should be created
        self.assertEqual(StravaAccount.objects.count(), 0)

    def test_handle_exception_in_signal(self):
        """Test exception handling in the signal."""
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account)
        mock_sociallogin = self.create_mock_sociallogin(self.user1, social_account, social_token)

        # Mock StravaAccount.objects.update_or_create to raise an exception
        with patch('apps.runs.models.StravaAccount.objects.update_or_create') as mock_update_or_create:
            mock_update_or_create.side_effect = Exception("Database error")

            create_or_update_strava_account_on_add(
                sender=None,
                request=None,
                sociallogin=mock_sociallogin
            )

    def test_delete_strava_account_on_remove(self):
        """Test deleting StravaAccount when social account is removed."""
        # Create StravaAccount
        strava_account = StravaAccount.objects.create(
            user=self.user1,
            athlete_id=self.athlete_id,
            access_token=self.access_token,
            refresh_token=self.refresh_token,
            token_expires_at=self.expires_at
        )

        # Create social account
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)

        # Trigger the signal
        delete_strava_account_on_remove(
            sender=None,
            request=None,
            socialaccount=social_account
        )

        # Verify StravaAccount was deleted
        self.assertEqual(StravaAccount.objects.count(), 0)

    def test_handle_missing_strava_account_on_remove(self):
        """Test handling when StravaAccount doesn't exist for removal."""
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)

        delete_strava_account_on_remove(
            sender=None,
            request=None,
            socialaccount=social_account
        )

    def test_ignore_non_strava_provider_on_remove(self):
        """Test that non-Strava providers are ignored on removal."""
        social_account = self.create_social_account(self.user1, provider='google')

        # This should not raise any exceptions
        delete_strava_account_on_remove(
            sender=None,
            request=None,
            socialaccount=social_account
        )

    def test_handle_exception_on_remove(self):
        """Test exception handling in removal signal."""
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)

        with patch('apps.runs.models.StravaAccount.objects.filter') as mock_filter:
            mock_filter.side_effect = Exception("Database error")

            delete_strava_account_on_remove(
                sender=None,
                request=None,
                socialaccount=social_account
            )

    def test_sync_strava_token_on_update(self):
        """Test syncing StravaAccount when SocialToken is updated."""
        # Create StravaAccount with old token data
        strava_account = StravaAccount.objects.create(
            user=self.user1,
            athlete_id=self.athlete_id,
            access_token='old_access_token',
            refresh_token='old_refresh_token',
            token_expires_at=timezone.now()
        )

        # Create social account and token
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(
            social_account,
            token='new_access_token',
            token_secret='new_refresh_token',
            expires_at=self.expires_at
        )

        # Trigger the signal (simulate token update)
        sync_strava_token_on_update(
            sender=SocialToken,
            instance=social_token,
            created=False
        )

        # Verify StravaAccount was updated
        strava_account.refresh_from_db()
        self.assertEqual(strava_account.access_token, 'new_access_token')
        self.assertEqual(strava_account.refresh_token, 'new_refresh_token')
        self.assertEqual(strava_account.token_expires_at, self.expires_at)

    def test_sync_partial_token_update(self):
        """Test syncing when only some token fields are updated."""
        # Create StravaAccount
        strava_account = StravaAccount.objects.create(
            user=self.user1,
            athlete_id=self.athlete_id,
            access_token='old_access_token',
            refresh_token=self.refresh_token,  # Keep same
            token_expires_at=self.expires_at  # Keep same
        )

        # Create social account and token
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(
            social_account,
            token='new_access_token',  # Only this changes
            token_secret=self.refresh_token,
            expires_at=self.expires_at
        )

        sync_strava_token_on_update(
            sender=SocialToken,
            instance=social_token,
            created=False
        )

        strava_account.refresh_from_db()
        self.assertEqual(strava_account.access_token, 'new_access_token')

    def test_sync_no_changes_needed(self):
        """Test when no token changes are needed."""
        # Create StravaAccount with same token data
        strava_account = StravaAccount.objects.create(
            user=self.user1,
            athlete_id=self.athlete_id,
            access_token=self.access_token,
            refresh_token=self.refresh_token,
            token_expires_at=self.expires_at
        )

        # Create social account and token with same data
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account)

        sync_strava_token_on_update(
            sender=SocialToken,
            instance=social_token,
            created=False
        )

    def test_sync_strava_account_not_found(self):
        """Test handling when StravaAccount doesn't exist for token update."""
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account)

        sync_strava_token_on_update(
            sender=SocialToken,
            instance=social_token,
            created=False
        )

    def test_ignore_non_strava_token_update(self):
        """Test that non-Strava token updates are ignored."""
        social_account = self.create_social_account(self.user1, provider='google')
        social_token = self.create_social_token(social_account)

        # This should not raise any exceptions or create logs
        sync_strava_token_on_update(
            sender=SocialToken,
            instance=social_token,
            created=False
        )

    def test_sync_handle_missing_token_secret(self):
        """Test handling when token_secret is None."""
        strava_account = StravaAccount.objects.create(
            user=self.user1,
            athlete_id=self.athlete_id,
            access_token='old_token',
            refresh_token='old_refresh',
            token_expires_at=self.expires_at
        )

        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(
            social_account,
            token='new_token',
            token_secret=None  # No refresh token
        )

        sync_strava_token_on_update(
            sender=SocialToken,
            instance=social_token,
            created=False
        )

        strava_account.refresh_from_db()
        self.assertEqual(strava_account.access_token, 'new_token')
        self.assertEqual(strava_account.refresh_token, 'test_refresh_token')  # standard token

    def test_sync_exception_handling(self):
        """Test exception handling in token sync."""
        social_account = self.create_social_account(self.user1, extra_data=self.extra_data)
        social_token = self.create_social_token(social_account)

        with patch('apps.runs.models.StravaAccount.objects.get') as mock_get:
            mock_get.side_effect = Exception("Database error")

            sync_strava_token_on_update(
                sender=SocialToken,
                instance=social_token,
                created=False
            )


from allauth.socialaccount.adapter import get_adapter

from apps.users.forms import (
    BaseProfileMixin,
    CustomSignupForm,
    CustomSocialSignupForm,
    ProfileCompletionForm
)

class BaseProfileMixinTestCase(TestCase):
    """Tests for the BaseProfileMixin."""

    def setUp(self):
        """Set up test fixtures."""
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123'
        )

    def test_add_profile_fields(self):
        """Test that profile fields are added correctly."""
        # Create a form that uses the mixin
        class TestForm(BaseProfileMixin):
            def __init__(self):
                self.fields = {}
                self.add_profile_fields()

        form = TestForm()

        # Check that all expected fields are added
        expected_fields = ['first_name', 'last_name', 'date_of_birth', 'gender', 'country']
        for field_name in expected_fields:
            self.assertIn(field_name, form.fields)

        # Check field properties
        self.assertEqual(form.fields['first_name'].max_length, 30)
        self.assertFalse(form.fields['first_name'].required)
        self.assertEqual(form.fields['first_name'].label, 'First Name (optional)')

        self.assertEqual(form.fields['last_name'].max_length, 30)
        self.assertFalse(form.fields['last_name'].required)

        self.assertFalse(form.fields['date_of_birth'].required)
        # Check that it's a DateInput widget with type='date'

        from django.forms.widgets import DateInput
        self.assertIsInstance(form.fields['date_of_birth'].widget, DateInput)

        # Check gender choices
        gender_choices = form.fields['gender'].choices
        expected_choices = [
            ('', 'Select gender...'),
            ('M', 'Man'),
            ('W', 'Woman'),
            ('O', 'Other'),
            ('P', 'Prefer not to disclose')
        ]
        self.assertEqual(gender_choices, expected_choices)
        self.assertFalse(form.fields['gender'].required)
        self.assertEqual(form.fields['gender'].initial, '')

        self.assertFalse(form.fields['country'].required)

    def test_save_profile_data(self):
        """Test saving profile data to user instance."""
        class TestForm(BaseProfileMixin):
            def __init__(self, data):
                self.cleaned_data = data

        form_data = {
            'first_name': 'John',
            'last_name': 'Doe',
            'date_of_birth': date(1990, 5, 15),
            'gender': 'M',
            'country': 'US'
        }

        form = TestForm(form_data)
        updated_user = form.save_profile_data(self.user)

        # Check that user data was updated
        self.assertEqual(updated_user.first_name, 'John')
        self.assertEqual(updated_user.last_name, 'Doe')
        self.assertEqual(updated_user.date_of_birth, date(1990, 5, 15))
        self.assertEqual(updated_user.gender, 'M')
        self.assertEqual(updated_user.country, 'US')

        # Verify user was saved to database
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'John')

    def test_save_profile_data_with_empty_values(self):
        """Test saving profile data with empty/None values."""
        class TestForm(BaseProfileMixin):
            def __init__(self, data):
                self.cleaned_data = data

        form_data = {
            'first_name': '',
            'last_name': '',
            'date_of_birth': None,
            'gender': '',
            'country': None
        }

        form = TestForm(form_data)
        updated_user = form.save_profile_data(self.user)

        self.assertEqual(updated_user.first_name, '')
        self.assertEqual(updated_user.last_name, '')
        self.assertIsNone(updated_user.date_of_birth)
        self.assertEqual(updated_user.gender, '')
        self.assertFalse(updated_user.country)

    def test_save_profile_data_with_missing_keys(self):
        """Test saving profile data when some keys are missing from cleaned_data."""
        class TestForm(BaseProfileMixin):
            def __init__(self, data):
                self.cleaned_data = data

        form_data = {
            'first_name': 'Jane',
            # Missing other fields
        }

        form = TestForm(form_data)
        updated_user = form.save_profile_data(self.user)

        self.assertEqual(updated_user.first_name, 'Jane')
        self.assertEqual(updated_user.last_name, '')
        self.assertIsNone(updated_user.date_of_birth)
        self.assertEqual(updated_user.gender, 'P')
        self.assertFalse(updated_user.country)


class CustomSignupFormTestCase(TestCase):
    """Tests for the CustomSignupForm."""

    def setUp(self):
        """Set up test fixtures."""
        self.factory = RequestFactory()
        self.request = self.factory.post('/accounts/signup/')

    def test_form_initialization(self):
        """Test that form initializes correctly with proper field styling."""
        form = CustomSignupForm()

        # Check that profile fields are added
        expected_fields = [
            'email', 'password1', 'password2',
            'first_name', 'last_name', 'date_of_birth',
            'gender', 'country'
        ]
        for field_name in expected_fields:
            self.assertIn(field_name, form.fields)

        # Check Bootstrap classes are added
        self.assertIn('form-control', form.fields['email'].widget.attrs['class'])
        self.assertIn('form-control', form.fields['password1'].widget.attrs['class'])
        self.assertIn('form-control', form.fields['password2'].widget.attrs['class'])

        # Check placeholders
        self.assertEqual(form.fields['email'].widget.attrs['placeholder'], 'Enter your email address')
        self.assertEqual(form.fields['password1'].widget.attrs['placeholder'], 'Create a strong password')
        self.assertEqual(form.fields['password2'].widget.attrs['placeholder'], 'Confirm your password')

    def test_field_ordering(self):
        """Test that fields are ordered correctly."""
        form = CustomSignupForm()
        field_names = list(form.fields.keys())

        expected_order = [
            'email', 'password1', 'password2',
            'first_name', 'last_name', 'date_of_birth',
            'gender', 'country'
        ]
        self.assertEqual(field_names, expected_order)

    def test_valid_form_submission(self):
        """Test form validation with valid data."""
        form_data = {
            'email': 'newuser@example.com',
            'password1': 'testpass123',
            'password2': 'testpass123',
            'first_name': 'John',
            'last_name': 'Doe',
            'date_of_birth': '1990-05-15',
            'gender': 'M',
            'country': 'US'
        }

        form = CustomSignupForm(data=form_data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

    def test_form_with_minimal_data(self):
        """Test form validation with only required fields."""
        form_data = {
            'email': 'minimal@example.com',
            'password1': 'testpass123',
            'password2': 'testpass123',
            # Optional fields left empty
        }

        form = CustomSignupForm(data=form_data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

    def test_invalid_email(self):
        """Test form validation with invalid email."""
        form_data = {
            'email': 'invalid-email',
            'password1': 'testpass123',
            'password2': 'testpass123',
        }

        form = CustomSignupForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)

    def test_password_mismatch(self):
        """Test form validation with mismatched passwords."""
        form_data = {
            'email': 'test@example.com',
            'password1': 'testpass123',
            'password2': 'differentpass',
        }

        form = CustomSignupForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn('password2', form.errors)

    def test_invalid_date_of_birth(self):
        """Test form validation with invalid date of birth."""
        form_data = {
            'email': 'test@example.com',
            'password1': 'testpass123',
            'password2': 'testpass123',
            'date_of_birth': 'invalid-date',
        }

        form = CustomSignupForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn('date_of_birth', form.errors)

    @patch('apps.users.forms.BaseProfileMixin.save_profile_data')
    def test_save_method(self, mock_save_profile):
        """Test that save method calls parent save and profile save."""
        form_data = {
            'email': 'save@example.com',
            'password1': 'testpass123',
            'password2': 'testpass123',
            'first_name': 'Jane',
        }

        form = CustomSignupForm(data=form_data)
        self.assertTrue(form.is_valid())

        # Mock the parent save method
        with patch('allauth.account.forms.SignupForm.save') as mock_parent_save:
            mock_user = User(email='save@example.com')
            mock_parent_save.return_value = mock_user
            mock_save_profile.return_value = mock_user

            result = form.save(self.request)

            # Verify parent save was called
            mock_parent_save.assert_called_once_with(self.request)
            # Verify profile save was called with the user
            mock_save_profile.assert_called_once_with(mock_user)
            self.assertEqual(result, mock_user)


class CustomSocialSignupFormTestCase(TestCase):
    """Tests for the CustomSocialSignupForm."""

    def setUp(self):
        """Set up test fixtures."""
        self.factory = RequestFactory()
        self.request = self.factory.post('/accounts/social/signup/')

        # Create social app
        self.google_app = SocialApp.objects.create(
            provider='google',
            name='Google',
            client_id='test_google_client_id',
            secret='test_google_secret'
        )

        self.strava_app = SocialApp.objects.create(
            provider='strava',
            name='Strava',
            client_id='test_strava_client_id',
            secret='test_strava_secret'
        )

    def create_mock_sociallogin(self, provider, extra_data):
        """Helper method to create mock sociallogin object."""
        mock_sociallogin = MagicMock()
        mock_sociallogin.account.provider = provider
        mock_sociallogin.account.extra_data = extra_data
        return mock_sociallogin

    def test_form_initialization_without_social_account(self):
        """Test form initialization without social account data."""
        google_data = {
            'given_name': 'John',
            'family_name': 'Doe',
            'email': 'john.doe@gmail.com'
        }

        mock_sociallogin = self.create_mock_sociallogin('google', google_data)
        form = CustomSocialSignupForm(sociallogin=mock_sociallogin)

        # Check that profile fields are added
        expected_fields = ['first_name', 'last_name', 'date_of_birth', 'gender', 'country']
        for field_name in expected_fields:
            self.assertIn(field_name, form.fields)

    def test_populate_from_google_account(self):
        """Test pre-population from Google account data."""
        google_data = {
            'given_name': 'John',
            'family_name': 'Doe',
            'email': 'john.doe@gmail.com'
        }

        mock_sociallogin = self.create_mock_sociallogin('google', google_data)
        form = CustomSocialSignupForm(sociallogin=mock_sociallogin)

        form.populate_from_social_account()

        self.assertEqual(form.fields['first_name'].initial, 'John')
        self.assertEqual(form.fields['last_name'].initial, 'Doe')

    def test_populate_from_strava_account(self):
        """Test pre-population from Strava account data."""
        strava_data = {
            'firstname': 'Jane',
            'lastname': 'Smith',
            'sex': 'F',
            'country': 'US'
        }

        mock_sociallogin = self.create_mock_sociallogin('strava', strava_data)
        form = CustomSocialSignupForm(sociallogin=mock_sociallogin)
        form.populate_from_social_account()

        self.assertEqual(form.fields['first_name'].initial, 'Jane')
        self.assertEqual(form.fields['last_name'].initial, 'Smith')
        self.assertEqual(form.fields['gender'].initial, 'W')  # F maps to W
        self.assertEqual(form.fields['country'].initial, 'US')

    def test_populate_from_strava_male_gender(self):
        """Test Strava male gender mapping."""
        strava_data = {
            'firstname': 'John',
            'sex': 'M'
        }

        mock_sociallogin = self.create_mock_sociallogin('strava', strava_data)
        form = CustomSocialSignupForm(sociallogin=mock_sociallogin)
        form.populate_from_social_account()

        self.assertEqual(form.fields['gender'].initial, 'M')

    def test_populate_from_incomplete_social_data(self):
        """Test handling of incomplete social account data."""
        incomplete_data = {
            'given_name': 'John'
            # Missing family_name and other fields
        }

        mock_sociallogin = self.create_mock_sociallogin('google', incomplete_data)
        form = CustomSocialSignupForm(sociallogin=mock_sociallogin)
        form.populate_from_social_account()

        self.assertEqual(form.fields['first_name'].initial, 'John')
        # Other fields should remain at their default initial values
        self.assertIsNone(form.fields['last_name'].initial)

    @patch('apps.users.forms.BaseProfileMixin.save_profile_data')
    def test_social_save_method(self, mock_save_profile):
        """Test that social save method works correctly."""
        form_data = {
            'email': 'socialsave@example.com',
            'first_name': 'John',
        }

        google_data = {
            'given_name': 'John',
            'family_name': 'Doe',
            'email': 'socialsave@example.com'
        }

        mock_sociallogin = self.create_mock_sociallogin('google', google_data)
        form = CustomSocialSignupForm(data=form_data, sociallogin=mock_sociallogin)
        self.assertTrue(form.is_valid())

        with patch('allauth.socialaccount.forms.SignupForm.save') as mock_parent_save:
            mock_user = User(email='socialsave@example.com')
            mock_parent_save.return_value = mock_user
            mock_save_profile.return_value = mock_user

            result = form.save(self.request)

            mock_parent_save.assert_called_once_with(self.request)
            mock_save_profile.assert_called_once_with(mock_user)
            self.assertEqual(result, mock_user)


class ProfileCompletionFormTestCase(TestCase):
    """Tests for the ProfileCompletionForm."""

    def setUp(self):
        """Set up test fixtures."""
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123',
            first_name='Existing',
            last_name='User'
        )

    def test_form_initialization_without_user(self):
        """Test form initialization without user."""
        form = ProfileCompletionForm()

        # Check that profile fields are added
        expected_fields = ['first_name', 'last_name', 'date_of_birth', 'gender', 'country']
        for field_name in expected_fields:
            self.assertIn(field_name, form.fields)

        # Check that no initial values are set
        for field_name in expected_fields:
            self.assertIn(form.fields[field_name].initial, [None, ''])

    def test_form_initialization_with_user(self):
        """Test form initialization with existing user data."""
        # Update user with some profile data
        self.user.date_of_birth = date(1985, 3, 20)
        self.user.gender = 'M'
        self.user.country = 'GB'
        self.user.save()

        form = ProfileCompletionForm(user=self.user)

        # Check that form is pre-populated with user data
        self.assertEqual(form.fields['first_name'].initial, 'Existing')
        self.assertEqual(form.fields['last_name'].initial, 'User')
        self.assertEqual(form.fields['date_of_birth'].initial, date(1985, 3, 20))
        self.assertEqual(form.fields['gender'].initial, 'M')
        self.assertEqual(form.fields['country'].initial, 'GB')

    def test_form_initialization_with_user_empty_gender(self):
        """Test form initialization when user has empty gender."""
        # User has no gender set
        self.user.gender = None
        self.user.save()

        form = ProfileCompletionForm(user=self.user)
        self.assertEqual(form.fields['gender'].initial, '')

    def test_valid_profile_completion_form(self):
        """Test form validation with valid data."""
        form_data = {
            'first_name': 'Updated',
            'last_name': 'Name',
            'date_of_birth': '1990-01-01',
            'gender': 'W',
            'country': 'FR'
        }

        form = ProfileCompletionForm(user=self.user, data=form_data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

    def test_profile_completion_form_with_partial_data(self):
        """Test form with only some fields filled."""
        form_data = {
            'first_name': 'Partial',
            'gender': 'O',
            # Other fields left empty
        }

        form = ProfileCompletionForm(user=self.user, data=form_data)
        self.assertTrue(form.is_valid(), f"Form errors: {form.errors}")

    def test_save_method_with_user(self):
        """Test save method updates user profile."""
        form_data = {
            'first_name': 'Completed',
            'last_name': 'Profile',
            'date_of_birth': '1992-06-15',
            'gender': 'P',
            'country': 'DE'
        }

        form = ProfileCompletionForm(user=self.user, data=form_data)
        self.assertTrue(form.is_valid())

        result = form.save()

        # Check that user was updated
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Completed')
        self.assertEqual(self.user.last_name, 'Profile')
        self.assertEqual(self.user.date_of_birth, date(1992, 6, 15))
        self.assertEqual(self.user.gender, 'P')
        self.assertEqual(self.user.country, 'DE')
        self.assertEqual(result, self.user)

    def test_save_method_without_user(self):
        """Test save method returns None when no user is provided."""
        form = ProfileCompletionForm(user=None)
        result = form.save()
        self.assertIsNone(result)

    def test_save_method_with_empty_form(self):
        """Test save method with empty form data."""
        form_data = {}

        form = ProfileCompletionForm(user=self.user, data=form_data)
        self.assertTrue(form.is_valid())  # All fields are optional

        result = form.save()

        # User should be updated with empty/default values
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, '')
        self.assertEqual(self.user.gender, '')
        self.assertEqual(result, self.user)


class FormWidgetAndStylingTestCase(TestCase):
    """Tests for form widget styling and Bootstrap classes."""

    def create_mock_sociallogin(self, provider, extra_data):
        """Helper method to create mock sociallogin object."""
        mock_sociallogin = MagicMock()
        mock_sociallogin.account.provider = provider
        mock_sociallogin.account.extra_data = extra_data
        return mock_sociallogin

    def test_custom_signup_form_styling(self):
        """Test that CustomSignupForm has proper Bootstrap styling."""
        form = CustomSignupForm()

        # Check Bootstrap classes
        self.assertIn('form-control', form.fields['email'].widget.attrs['class'])
        self.assertIn('form-control', form.fields['password1'].widget.attrs['class'])
        self.assertIn('form-control', form.fields['password2'].widget.attrs['class'])
        self.assertIn('form-control', form.fields['first_name'].widget.attrs['class'])
        self.assertIn('form-control', form.fields['last_name'].widget.attrs['class'])
        self.assertIn('form-control', form.fields['date_of_birth'].widget.attrs['class'])
        self.assertIn('form-select', form.fields['gender'].widget.attrs['class'])
        self.assertIn('form-select', form.fields['country'].widget.attrs['class'])

    def test_social_signup_form_styling(self):
        """Test that CustomSocialSignupForm has proper styling."""
        strava_data = {
            'firstname': 'John',
            'sex': 'M'
        }

        mock_sociallogin = self.create_mock_sociallogin('strava', strava_data)
        form = CustomSocialSignupForm(sociallogin=mock_sociallogin)

        # Check that profile fields have proper styling
        self.assertIn('form-control', form.fields['first_name'].widget.attrs['class'])
        self.assertIn('form-select', form.fields['gender'].widget.attrs['class'])

    def test_profile_completion_form_styling(self):
        """Test that ProfileCompletionForm has proper styling."""
        form = ProfileCompletionForm()

        # Check styling is applied through mixin
        self.assertIn('form-control', form.fields['first_name'].widget.attrs['class'])
        self.assertIn('form-select', form.fields['gender'].widget.attrs['class'])

    def test_form_placeholders(self):
        """Test that forms have appropriate placeholders."""
        form = CustomSignupForm()

        self.assertEqual(form.fields['email'].widget.attrs['placeholder'], 'Enter your email address')
        self.assertEqual(form.fields['first_name'].widget.attrs['placeholder'], 'Enter your first name')
        self.assertEqual(form.fields['last_name'].widget.attrs['placeholder'], 'Enter your last name')

    def test_select_field_empty_labels(self):
        """Test that select fields have proper empty labels."""
        form = CustomSignupForm()

        # Check gender choices include empty option
        gender_choices = form.fields['gender'].choices
        self.assertEqual(gender_choices[0], ('', 'Select gender...'))

        # Check country field has empty label
        # Note: This depends on django-countries implementation
        self.assertFalse(form.fields['country'].required)