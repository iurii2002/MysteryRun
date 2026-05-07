"""
URL configuration for MysteryRun events application.

This module defines URL patterns for the mystery running events functionality,
including event browsing, registration, result submission, user dashboards,
and administrative verification workflows.

URL Structure:
- /events/ - Main events section (redirects to upcoming)
- /events/upcoming/ - List of upcoming mystery events
- /events/past/ - List of completed events
- /events/<id>/ - Individual event details and management
- /events/my_events/ - User's personal event dashboard
- /events/verification/ - Admin verification interface

App Namespace: 'runs'
"""

from django.urls import path
from . import views
from django.views.generic.base import RedirectView

app_name = 'runs'

urlpatterns = [
    # ==========================================================================
    # EVENT BROWSING AND INFORMATION
    # ==========================================================================

    path('', RedirectView.as_view(url='upcoming/'), name='event_list'),
    # Redirects root events URL to upcoming events for better UX

    path('upcoming/', views.upcoming_events, name='upcoming_events'),
    # Display list of mystery events that are upcoming or in waiting phase
    # Shows events users can still register for

    path('past/', views.past_events, name='past_events'),
    # Display list of completed mystery events with results and statistics
    # Useful for browsing historical event data

    path('<int:event_id>/', views.event_detail, name='event_detail'),
    # Individual event details page showing:
    # - Event information and rules
    # - Registration status and participant list
    # - Current event status (upcoming/waiting/running/finished)

    path('<int:event_id>/result/', views.event_result, name='event_result'),
    # Public results page for a specific event showing:
    # - Leaderboard with completion times
    # - Statistics and participant achievements
    # - Event summary information

    # ==========================================================================
    # USER EVENT INTERACTIONS
    # ==========================================================================

    path('<int:event_id>/register/', views.event_registration, name='event_registration'),
    # Event registration form allowing users to:
    # - Select preferred distance
    # - Agree to terms and conditions
    # - Configure notification preferences
    # - Proceed to payment if required

    path('<int:event_id>/submit_result/', views.submit_result, name='submit_result'),
    # Result submission interface for participants to:
    # - Upload activity screenshots
    # - Enter manual activity data
    # - Submit Strava-connected activities
    # - Add notes about their run

    path('<int:event_id>/payment/<str:registration_id>', views.payment_for_event, name='payment'),
    # Payment processing page for event registration fees
    # TODO: Implement payment gateway integration
    # Handles registration confirmation after successful payment

    # ==========================================================================
    # USER DASHBOARD AND PERSONAL EVENT MANAGEMENT
    # ==========================================================================

    path('my_events/', views.user_events, name='user_events'),
    # Personal dashboard showing user's:
    # - Current event registrations
    # - Upcoming events they're registered for
    # - Past participations and results
    # - Registration and payment status

    path('my_events/<int:event_id>', views.user_event_result, name='user_event_result'),
    # Detailed view of user's participation in a specific event:
    # - Registration details and status
    # - Submitted activity/result information
    # - Verification status and admin notes
    # - Option to edit result if allowed

    # ==========================================================================
    # ADMINISTRATIVE VERIFICATION SYSTEM
    # ==========================================================================

    path('verification/', views.verification_dashboard, name='verification_dashboard'),
    # Administrative dashboard for result verification showing:
    # - Pending results requiring review
    # - Recently verified/rejected results
    # - Verification statistics and workflow tools
    # - Filters for different verification statuses

    path('verification/result/<int:result_id>/', views.verify_result, name='verify_result'),
    # Individual result verification interface allowing admins to:
    # - Review submitted activity data and screenshots
    # - Verify activity authenticity and compliance
    # - Approve, reject, or request additional information
    # - Add verification notes for record-keeping

    path('permission-denied/', views.permission_not_granted, name='permission_not_granted'),

    # ==========================================================================
    # STRAVA WEBHOOK CONNECTION
    # ==========================================================================

    path('webhook/strava', views.webhook_callback, name='strava_webhook_callback'),
    # Used explicitly to connect to strava webhook:


    # ==========================================================================
    # FUTURE ENHANCEMENTS (COMMENTED OUT)
    # ==========================================================================

    # path('<int:event_id>/edit-result/', views.event_result_edit, name='event_result_edit'),
    # TODO: Consider implementing result editing functionality
    # Would allow users to modify submitted results within certain time limits
    # Need to consider implications for event integrity and verification workflow
]