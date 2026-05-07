import logging
import json
import time
from typing import Dict, List, Any, Optional
from django.conf import settings
from django.template.loader import render_to_string
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.core.exceptions import ValidationError, FieldError

from .providers import EmailProvider, TelegramProvider, WhatsAppProvider, SMSProvider
from .models import NotificationSettings
from ..runs.models import EventRegistration

logger = logging.getLogger(__name__)
User = get_user_model()

class NotificationService:
    def __init__(self):
        self.providers = {
            'email': EmailProvider(),
            'telegram': TelegramProvider(),
            'whatsapp': WhatsAppProvider(),
            'sms': SMSProvider()
        }
        logger.debug("NotificationService initialized")

        self.whats_app_templates_cid = {
            'race_started': 'HX19a3106ccc649231d15b4e892d16ac85',
            'result_verified': 'HX0fe98e26d0570f95c19305a5b3942411',
            'result_submitted': 'HX997884ad9db90759dd948e370e58b53e',
            'result_rejected': 'HXecc2a1028b3402d7305fed7e2acdac2c',
        }

        self.whats_app_templates_inputs = {
            'race_started': {'race_name': '', 'distance': 0, 'started': '', 'deadline': '', 'link': ''},
            'result_verified': {'event': '', 'distance': 0.0, 'time_formatted': '', 'net_time_formatted': '',
                                'pace_formatted': '', 'link_results': '', 'link_events': ''},
            'result_submitted': {'event': '', 'distance': 0.0, 'time': '', 'submitted_time': '', 'link': ''},
            'result_rejected': {'name': '', 'distance': 0.0, 'reason': '', 'link': ''},
        }

    # ============================================================================
    # Race Start
    # ============================================================================

    def notify_race_participants_race_started(self, event_id: int) -> Dict[str, Any]:
        start_time = timezone.now()
        logger.info(f"Starting race notifications for event {event_id}")

        try:
            from apps.runs.models import Event, EventRegistration

            event = Event.objects.get(id=event_id)
            registrations = EventRegistration.objects.filter(
                event=event,
                status='confirmed',
            ).select_related('user', 'user__notification_settings')

            participants_count = registrations.count()
            logger.info(f"Found {participants_count} participants for event {event_id}")

            if participants_count == 0:
                return self._create_empty_stats(event_id, start_time)

            context = self._prepare_race_context(event)

            results = {
                'event_id': event_id,
                'total_participants': participants_count,
                'successful_notifications': 0,
                'failed_notifications': 0,
                'channel_stats': {
                    'email': {'success': 0, 'error': 0},
                    'telegram': {'success': 0, 'error': 0},
                    'whatsapp': {'success': 0, 'error': 0},
                    'sms': {'success': 0, 'error': 0}
                },
                'start_time': start_time.isoformat(),
                'errors': []
            }

            for registration in registrations:
                try:
                    user_result = self._send_race_start_notification_to_user(
                        registration.user,
                        context,
                        registration
                    )

                    self._update_results(results, user_result)
                    # temporary solution to not send a lot of emails at once
                    logger.info('Sleeping 10 seconds before next iteration')
                    time.sleep(10)

                except Exception as e:
                    logger.error(f"Error notifying user {registration.user.id}: {e}")
                    results['failed_notifications'] += 1
                    results['errors'].append(f"User {registration.user.id}: {str(e)}")

            end_time = timezone.now()
            results['end_time'] = end_time.isoformat()
            results['duration_seconds'] = (end_time - start_time).total_seconds()

            self._log_final_stats(results)
            return results

        except Exception as e:
            logger.error(f"Critical error in notify_race_participants: {e}")
            raise

    def _send_race_start_notification_to_user(self, user, context: Dict, registration=None) -> Dict[str, Any]:
        logger.info(f'Sending race notification to user {user}')

        try:
            settings = user.notification_settings
        except AttributeError:
            logger.warning(f"User {user.id} has no notification settings")
            return {'success_channels': [], 'error_channels': [], 'total_sent': 0}

        result = {
            'user_id': user.id,
            'success_channels': [],
            'error_channels': [],
            'total_sent': 0
        }

        if settings.email_enabled and user.email:
            success = self._send_email_race_start_notification(user, context, registration)
            if success:
                result['success_channels'].append('email')
            else:
                result['error_channels'].append('email')

        if settings.telegram_enabled and settings.telegram_chat_id:
            success = self._send_telegram_race_start_notification(settings, context, registration)
            if success:
                result['success_channels'].append('telegram')
            else:
                result['error_channels'].append('telegram')

        if settings.whatsapp_enabled and settings.phone_number:
            success = self._send_whatsapp_race_start_notification(settings, context, registration)
            if success:
                result['success_channels'].append('whatsapp')
            else:
                result['error_channels'].append('whatsapp')

        # todo sms used only for highly important notifications
        # if settings.sms_enabled and settings.phone_number:
        #     success = self._send_sms_race_notification(settings, context)
        #     if success:
        #         result['success_channels'].append('sms')
        #     else:
        #         result['error_channels'].append('sms')

        result['total_sent'] = len(result['success_channels'])
        return result

    def _send_email_race_start_notification(self, user, context: Dict, registration: EventRegistration) -> bool:
        subject = "🚨 Mystery Run Activated! Your 24-hour challenge begins now"
        logger.info(f'Sending email to {user.email}')

        try:
            updated_context = {
                'user': str(registration.user.first_name) + ' ' + str(registration.user.last_name),
                'distance': registration.distance,
                'context': context,
                'event_name': context.get('event_name', 'MysteryRun'),
            }

            logger.info(f"Rendering plain text template for {user.email}")
            email_plain_message = render_to_string('account/email/race_notifications/race_start_plain.txt',
                                                   context=updated_context)

            logger.info(f"Rendering HTML template for {user.email}")
            email_html_message = render_to_string('account/email/race_notifications/race_start.html',
                                                  context=updated_context)

            logger.info(f"Templates rendered successfully, calling _send_email for {user.email}")
            result = self._send_email(user.email, subject, email_plain_message, email_html_message)

            if result:
                logger.info(f'Email successfully sent to {user.email}')
            else:
                logger.warning(f'Email failed to send to {user.email}')

            return result

        except Exception as e:
            logger.error(f'Error sending email to {user.email}: {type(e).__name__}: {str(e)}', exc_info=True)
            return False

    def _send_telegram_race_start_notification(self, settings: NotificationSettings, context: Dict, registration: EventRegistration) -> bool:

        logger.info(f'Sending tg message to {settings.telegram_chat_id}')
        event = context.get('event', 'n/a')
        message = f"""
🚨 *RACE STARTED!* 🚨

*{context.get('context_name', 'Mystery Run')}* is now ACTIVE!

⏰ *You have 24 hours to complete your run*
📏 *Distance:* {registration.distance}km
📅 *Started:* {context.get('trigger_time_formatted', 'now')}
⏰ *Deadline:* {context.get('deadline_formatted', 'in 24 hours')}

🏃‍♂️ *What to do now:*
1. Get your running gear ready
2. Start running anytime in the next 24h
3. Complete your run till the deadline
4. [Submit your result](https://mysteryrun.online/events/{event.id}/submit_result/)

The clock is ticking... Your mystery adventure awaits!

💪 Good luck, runner!
"""

        return self._send_tg(settings.telegram_chat_id, "Event started", message)

    def _send_whatsapp_race_start_notification(self, settings: NotificationSettings, context: Dict, registration:EventRegistration) -> bool:
        logger.info(f'Sending whatsapp message to {settings.phone_number}')
        event = context.get('event', 'n/a')

        message_inputs = self.whats_app_templates_inputs['race_started']
        message_inputs['race_name'] = context.get('context_name', 'Mystery Run')
        message_inputs['distance'] = str(float(registration.distance.distance_km))
        message_inputs['started'] = context.get('trigger_time_formatted', 'now')
        message_inputs['deadline'] = context.get('deadline_formatted', 'in 24 hours')
        message_inputs['link'] = f'https://mysteryrun.online/events/{event.id}/submit_result/'

        message_params = {
            'content_sid': self.whats_app_templates_cid['race_started'],
            'content_variables': json.dumps(message_inputs),
        }
        self._send_whatsapp(settings.phone_number, "Event Started", 'n/a', **message_params)

    def _update_results(self, results: Dict, user_result: Dict) -> None:
        if user_result['total_sent'] > 0:
            results['successful_notifications'] += 1
        else:
            results['failed_notifications'] += 1

        for channel in user_result['success_channels']:
            results['channel_stats'][channel]['success'] += 1

        for channel in user_result['error_channels']:
            results['channel_stats'][channel]['error'] += 1

    # ============================================================================
    # Race Result Status
    # ============================================================================

    def send_result_notification(self, result_id: int, verification_status: str) -> Dict[str, Any]:
        logger.info(f"Sending result verification status {verification_status} for result {result_id}")

        try:
            from apps.runs.models import EventResult

            result = EventResult.objects.select_related(
                'registration__user',
                'registration__user__notification_settings',
                'registration__event'
            ).get(id=result_id)

            user = result.registration.user

            context = self._prepare_result_context(result, verification_status)

            notification_result = self._send_result_notification_to_user(
                user, context, verification_status
            )

            logger.info(f"Result verification status {verification_status} sent to user {user.id}")
            return notification_result

        except Exception as e:
            logger.error(f"Error sending result verification status: {e}")
            raise

    def _send_result_notification_to_user(self, user: User, context: Dict, verification_status: str) -> Dict[str, Any]:

        if verification_status == 'pending':
            result = self._send_pending_result_status_to_user(
                user, context
            )
        elif verification_status == 'verified':
            result = self._send_verified_result_status_to_user(
                user, context
            )
        elif verification_status == 'rejected':
            result = self._send_rejected_result_status_to_user(
                user, context
            )
        else:
            logger.warning('Unhandled result status')
            return

        return result

    def _send_pending_result_status_to_user(self, user: User, context: Dict):
        try:
            settings = user.notification_settings
        except AttributeError:
            logger.warning(f"User {user.id} has no notification settings")
            return {'user_id': user.id, 'success_channels': [], 'error_channels': ['all'], 'total_sent': 0}

        event = context.get('event', 'MysteryRun')
        user_result = context.get('result')

        result = {
            'user_id': user.id,
            'success_channels': [],
            'error_channels': [],
            'total_sent': 0
        }

        if settings.email_enabled and user.email:

            email_context = {
                'event': event,
                'user_result': user_result,
            }

            email_subject = f'📊 Result Received - Under Review | {event.name}'
            email_plain_message = render_to_string('account/email/race_notifications/result_under_review.txt',
                                                   context=email_context)
            email_html_message = render_to_string('account/email/race_notifications/result_under_review.html',
                                                  context=email_context)

            success = self._send_email(
                recipient=user.email, subject=email_subject, plain_message=email_plain_message, html_message=email_html_message
            )
            if success:
                result['success_channels'].append('email')
            else:
                result['error_channels'].append('email')

        if settings.telegram_enabled and settings.telegram_chat_id:
            tg_message = f""" 
⏳ **Result Submitted - Under Review**

**{event.name}** - {user_result.distance}km

📊 **Your result has been received and is being reviewed by our team.**

⏱️ **Your Time:** {user_result.gross_time_formatted}
📏 **Distance:** {user_result.distance}km
📅 **Submitted:** {user_result.updated_at.strftime('%Y-%m-%d %H:%M')}

🔍 WHAT HAPPENS NEXT:
You'll be notified once verification is complete. This usually takes 24-48 hours.

Thank you for your patience!

🏆 [View Event Details](https://mysteryrun.online/events/{event.id}/)
"""

            success = self._send_tg(settings.telegram_chat_id, "Result Submitted - Under Review", tg_message)
            if success:
                result['success_channels'].append('telegram')
            else:
                result['error_channels'].append('telegram')

        if settings.whatsapp_enabled and settings.phone_number:
            message_inputs = self.whats_app_templates_inputs['result_submitted']
            message_inputs['event'] = event.name
            message_inputs['distance'] = str(user_result.distance)
            message_inputs['time'] = user_result.gross_time_formatted
            message_inputs['submitted_time'] = user_result.updated_at.strftime('%Y-%m-%d %H:%M')
            message_inputs['link'] = f'https://mysteryrun.online/events/{event.id}/'

            message_params = {
                'content_sid': self.whats_app_templates_cid['result_submitted'],
                'content_variables': json.dumps(message_inputs),
            }
            success = self._send_whatsapp(settings.phone_number, "Result Submitted - Under Review", 'n/a', **message_params)
            if success:
                result['success_channels'].append('whatsapp')
            else:
                result['error_channels'].append('whatsapp')

        result['total_sent'] = len(result['success_channels'])
        return result

    def _send_verified_result_status_to_user(self, user: User, context: Dict):
        try:
            settings = user.notification_settings
        except AttributeError:
            logger.warning(f"User {user.id} has no notification settings")
            return {'user_id': user.id, 'success_channels': [], 'error_channels': ['all'], 'total_sent': 0}

        event = context.get('event', 'MysteryRun')
        user_result = context.get('result')

        result = {
            'user_id': user.id,
            'success_channels': [],
            'error_channels': [],
            'total_sent': 0
        }

        if settings.email_enabled and user.email:

            email_context = {
                'event': event,
                'user_result': user_result,
            }

            email_subject = f'🎉 CONGRATULATIONS! Result Verified | {event.name}'
            email_plain_message = render_to_string(
                'account/email/race_notifications/result_verified.txt',
                context=email_context)
            email_html_message = render_to_string(
                'account/email/race_notifications/result_verified.html',
                context=email_context)

            success = self._send_email(
                recipient=user.email, subject=email_subject, plain_message=email_plain_message,
                html_message=email_html_message
            )
            if success:
                result['success_channels'].append('email')
            else:
                result['error_channels'].append('email')

        if settings.telegram_enabled and settings.telegram_chat_id:
            tg_message = f"""
🎉 **RESULT VERIFIED!** 🎉

**{event.name}** - {user_result.distance}km

✅ **Congratulations! Your result has been officially verified.**

🏆 **Your Performance:**
⏱️ Gross Time: {user_result.gross_time_formatted}
📏 Distance: {user_result.distance}km
⏱️ Net Time: {user_result.net_time_formatted}
⚡ Pace: {user_result.pace_formatted}

🏅 **You've successfully completed your mystery journey!**
📊 [View full result](https://mysteryrun.online/events/{event.id}/result/)

Ready for the next mystery adventure?
🏃‍♂️ [Find next event](https://mysteryrun.online/events)"""

            success = self._send_tg(settings.telegram_chat_id, "Result Verified", tg_message)
            if success:
                result['success_channels'].append('telegram')
            else:
                result['error_channels'].append('telegram')

        if settings.whatsapp_enabled and settings.phone_number:
            message_inputs = self.whats_app_templates_inputs['result_verified']
            message_inputs['event'] = event.name
            message_inputs['distance'] = str(user_result.distance)
            message_inputs['time_formatted'] = user_result.gross_time_formatted
            message_inputs['net_time_formatted'] = user_result.net_time_formatted
            message_inputs['pace_formatted'] = user_result.pace_formatted
            message_inputs['link_results'] = f'https://mysteryrun.online/events/{event.id}/result'
            message_inputs['link_events'] = f'https://mysteryrun.online/events'

            message_params = {
                'content_sid': self.whats_app_templates_cid['result_verified'],
                'content_variables': json.dumps(message_inputs),
            }
            success = self._send_whatsapp(settings.phone_number, "Result Verified", 'n/a', **message_params)

            if success:
                result['success_channels'].append('whatsapp')
            else:
                result['error_channels'].append('whatsapp')

        result['total_sent'] = len(result['success_channels'])
        return result

    def _send_rejected_result_status_to_user(self, user: User, context: Dict):
        try:
            settings = user.notification_settings
        except AttributeError:
            logger.warning(f"User {user.id} has no notification settings")
            return {'user_id': user.id, 'success_channels': [], 'error_channels': ['all'], 'total_sent': 0}

        event = context.get('event', 'MysteryRun')
        user_result = context.get('result')

        result = {
            'user_id': user.id,
            'success_channels': [],
            'error_channels': [],
            'total_sent': 0
        }

        if settings.email_enabled and user.email:

            email_context = {
                'event': event,
                'user_result': user_result,
            }

            email_subject = f'⚠️ Action Required - Result Needs Resubmission | {event.name}'
            email_plain_message = render_to_string(
                'account/email/race_notifications/result_rejected.txt',
                context=email_context)
            email_html_message = render_to_string(
                'account/email/race_notifications/result_rejected.html',
                context=email_context)

            success = self._send_email(
                recipient=user.email, subject=email_subject, plain_message=email_plain_message,
                html_message=email_html_message
            )
            if success:
                result['success_channels'].append('email')
            else:
                result['error_channels'].append('email')

        if settings.telegram_enabled and settings.telegram_chat_id:
            tg_message = f"""
⚠️ **Result Needs Attention**

**{event.name}** - {user_result.distance}km

❌ **Your submitted result requires resubmission.**

**Reason:** {user_result.verification_notes or 'Please check your submission details'}

📋 **Next Steps:**
1. Review the feedback above
2. Correct any issues
3. Resubmit your result before the deadline

📝 [Resubmit](https://mysteryrun.online/events/{event.id}/submit_result)
💬 Need help? Contact: mymysteryrun@gmail.com"""

            success = self._send_tg(settings.telegram_chat_id, "Result Rejected", tg_message)
            if success:
                result['success_channels'].append('telegram')
            else:
                result['error_channels'].append('telegram')

        if settings.whatsapp_enabled and settings.phone_number:
            message_inputs = self.whats_app_templates_inputs['result_rejected']
            message_inputs['name'] = event.name
            message_inputs['distance'] = str(user_result.distance)
            message_inputs['reason'] = user_result.verification_notes
            message_inputs['link'] = f'https://mysteryrun.online/events/{event.id}/submit_result'

            message_params = {
                'content_sid': self.whats_app_templates_cid['result_rejected'],
                'content_variables': json.dumps(message_inputs),
            }
            success = self._send_whatsapp(settings.phone_number, "Result Rejected", 'n/a', **message_params)
            if success:
                result['success_channels'].append('whatsapp')
            else:
                result['error_channels'].append('whatsapp')

        result['total_sent'] = len(result['success_channels'])
        return result

    # ============================================================================
    # Race did not finished notification
    # ============================================================================

    def send_triggered_event_notifications(self, event_id: int, type: int) -> Dict[str, Any]:
        """
        :param event_id:
        :param type: might be 6 or 22 for 6 hour and 22 hour notification
        :return:
        """
        start_time = timezone.now()
        logger.info(f"Starting send {type} hour notifications for event {event_id}")

        try:
            from apps.runs.models import Event, EventRegistration, EventResult

            event = Event.objects.get(id=event_id)
            registrations = EventRegistration.objects.filter(
                event=event,
                status='confirmed',
            ).select_related('user', 'user__notification_settings')


            participants_count = registrations.count()

            results = {
                'event_id': event_id,
                'total_participants': participants_count,
                'successful_notifications': 0,
                'failed_notifications': 0,
                'channel_stats': {
                    'email': {'success': 0, 'error': 0},
                    'telegram': {'success': 0, 'error': 0},
                    'whatsapp': {'success': 0, 'error': 0},
                    'sms': {'success': 0, 'error': 0}
                },
                'start_time': start_time.isoformat(),
                'errors': []
            }

            for registration in registrations:
                if registration.has_completed:
                    logger.info(f'{registration.user} already finished {event_id}')
                else:
                    logger.info(f"Sending notification to  {registration.user} for event {event_id}")

                    try:
                        context = self._prepare_race_context(event)

                        if type == 6:
                            user_result = self._send_hour_notification_to_user(
                                user=registration.user,
                                type=type,
                                context=context,
                                registration=registration,
                            )

                            self._update_results(results, user_result)
                            logger.info('Sleeping 10 seconds before next iteration')
                            time.sleep(10)

                        if type == 22:
                            user_result = self._send_hour_notification_to_user(
                                user=registration.user,
                                type=type,
                                context=context,
                                registration=registration,
                            )

                            self._update_results(results, user_result)
                            logger.info('Sleeping 10 seconds before next iteration')
                            time.sleep(10)


                    except Exception as e:
                        logger.error(f"Error notifying user {registration.user.id}: {e}")
                        results['failed_notifications'] += 1
                        results['errors'].append(f"User {registration.user.id}: {str(e)}")

            end_time = timezone.now()
            results['end_time'] = end_time.isoformat()
            results['duration_seconds'] = (end_time - start_time).total_seconds()

            self._log_final_stats(results)

        except Exception as e:
            logger.error(f"Critical error in send {type} notification: {e}")
            raise

    def _send_hour_notification_to_user(self, user, type:int, context: Dict, registration=None) -> Dict[str, Any]:
        logger.info(f'Sending notification to user {user}')

        try:
            settings = user.notification_settings
        except AttributeError:
            logger.warning(f"User {user.id} has no notification settings")
            return {'success_channels': [], 'error_channels': [], 'total_sent': 0}

        result = {
            'user_id': user.id,
            'success_channels': [],
            'error_channels': [],
            'total_sent': 0
        }

        if settings.email_enabled and user.email:
            if type == 6:
                success = self._send_email_6_hour_notification(user, context, registration)
            elif type == 22:
                success = self._send_email_22_hour_notification(user, context, registration)
            else:
                success = False
            if success:
                result['success_channels'].append('email')
            else:
                result['error_channels'].append('email')

        if settings.telegram_enabled and settings.telegram_chat_id:
            if type == 6:
                success = self._send_telegram_6_hour_notification(settings, context, registration)
            elif type == 22:
                success = self._send_telegram_22_hour_notification(user, context, registration)
            else:
                success = False
            if success:
                result['success_channels'].append('telegram')
            else:
                result['error_channels'].append('telegram')

        if settings.whatsapp_enabled and settings.phone_number:
            if type == 6:
                success = self._send_whatsapp_6_hour_notification(settings, context, registration)
            elif type == 22:
                success = self._send_whatsapp_22_hour_notification(user, context, registration)
            else:
                success = False
            if success:
                result['success_channels'].append('whatsapp')
            else:
                result['error_channels'].append('whatsapp')

        result['total_sent'] = len(result['success_channels'])
        return result

    def _send_email_6_hour_notification(self, user, context: Dict, registration: EventRegistration) -> bool:
        subject = "🚨 Mystery Run Event is Running! Your Still Has 18 hours to finish"
        logger.info(f'Sending email to {user.email}')

        try:
            updated_context = {
                'user': str(registration.user.first_name) + ' ' + str(registration.user.last_name),
                'distance': registration.distance,
                'context': context,
                'event_name': context.get('event_name', 'MysteryRun'),
            }

            logger.info(f"Rendering plain text template for {user.email}")
            email_plain_message = render_to_string('account/email/race_notifications/6_hour_notification.txt',
                                                   context=updated_context)

            logger.info(f"Rendering HTML template for {user.email}")
            email_html_message = render_to_string('account/email/race_notifications/6_hour_notification.html',
                                                  context=updated_context)

            logger.info(f"Templates rendered successfully, calling _send_email for {user.email}")
            result = self._send_email(user.email, subject, email_plain_message, email_html_message)

            if result:
                logger.info(f'Email successfully sent to {user.email}')
            else:
                logger.warning(f'Email failed to send to {user.email}')

            return result

        except Exception as e:
            logger.error(f'Error sending email to {user.email}: {type(e).__name__}: {str(e)}', exc_info=True)
            return False

    def _send_email_22_hour_notification(self, user, context: Dict, registration: EventRegistration) -> bool:
        subject = "🚨 Mystery Run Event is Almost Finished! But You Still May Participate"
        logger.info(f'Sending email to {user.email}')

        try:
            updated_context = {
                'user': str(registration.user.first_name) + ' ' + str(registration.user.last_name),
                'distance': registration.distance,
                'context': context,
                'event_name': context.get('event_name', 'MysteryRun'),
            }

            logger.info(f"Rendering plain text template for {user.email}")
            email_plain_message = render_to_string('account/email/race_notifications/22_hour_notification.txt',
                                                   context=updated_context)

            logger.info(f"Rendering HTML template for {user.email}")
            email_html_message = render_to_string('account/email/race_notifications/22_hour_notification.html',
                                                  context=updated_context)

            logger.info(f"Templates rendered successfully, calling _send_email for {user.email}")
            result = self._send_email(user.email, subject, email_plain_message, email_html_message)

            if result:
                logger.info(f'Email successfully sent to {user.email}')
            else:
                logger.warning(f'Email failed to send to {user.email}')

            return result

        except Exception as e:
            logger.error(f'Error sending email to {user.email}: {type(e).__name__}: {str(e)}', exc_info=True)
            return False

    def _send_telegram_6_hour_notification(self, user, context: Dict, registration: EventRegistration):
        # todo add
        pass

    def _send_telegram_22_hour_notification(self, user, context: Dict, registration: EventRegistration):
        # todo add
        pass

    def _send_whatsapp_6_hour_notification(self, user, context: Dict, registration: EventRegistration):
        # todo add
        pass

    def _send_whatsapp_22_hour_notification(self, user, context: Dict, registration: EventRegistration):
        # todo add
        pass

    # ============================================================================
    # Handle Email
    # ============================================================================

    def _send_email(self, recipient:str, subject: str, plain_message: str, html_message=None) -> bool:
        try:
            return self.providers['email'].send(
                recipient=recipient,
                subject=subject,
                message=plain_message,
                html_message=html_message
            )
        except Exception as e:
            logger.error(f"Email notification error for user {user.id}: {e}")
            return False

    def _send_tg(self, telegram_chat_id:str, subject: str, message: str, **kwargs):
        try:
            return self.providers['telegram'].send(
                recipient=telegram_chat_id,
                subject=subject,
                message=message,
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Telegram notification error: {e}")
            return False

    def _send_whatsapp(self, phone_number:str, subject:str, message:str, **kwargs):
        try:
            return self.providers['whatsapp'].send(
                phone_number,
                subject,
                message,
                **kwargs,
            )
        except Exception as e:
            logger.error(f"WhatsApp notification error: {e}")
            return False


    # ============================================================================
    # Test Notifications
    # ============================================================================

    def send_test_tg_notification(self, user_id: int) -> Dict[str, Any]:
        """
        Sending test notification to user
        """
        logger.info(f"Sending test notification to user {user_id}")

        try:
            user = User.objects.select_related('notification_settings').get(id=user_id)
            result = self._send_tg_test_notification_to_user(user)
            logger.info(f"Test notification sent to user {user_id}")
            return result

        except Exception as e:
            logger.error(f"Error sending test notification: {e}")
            raise

    def _send_tg_test_notification_to_user(self, user: User) -> Dict[str, Any]:
        try:
            settings = user.notification_settings
        except AttributeError:
            logger.warning(f"User {user.id} has no notification settings")
            return {'success_channels': [], 'error_channels': ['all'], 'total_sent': 0}

        result = {
            'user_id': user.id,
            'success_channels': [],
            'error_channels': [],
            'total_sent': 0
        }

        if settings.telegram_enabled and settings.telegram_chat_id:
            try:
                message = """
🧪 **Test Notification**

✅ **Great! Your Telegram notifications are working perfectly.**

You'll receive alerts for:
🚨 Race start notifications
📊 Result verification updates
🎯 Important event announcements

Ready for your next mystery journey! 🏃‍♂️⚡
        """

                success = self.providers['telegram'].send(
                    recipient=settings.telegram_chat_id,
                    subject="Test notification",
                    message=message,
                    parse_mode="Markdown"
                )

                if success:
                    result['success_channels'].append('telegram')
                else:
                    result['error_channels'].append('telegram')

            except Exception as e:
                logger.error(f"Test telegram notification error: {e}")
                result['error_channels'].append('telegram')

        result['total_sent'] = len(result['success_channels'])
        return result

    # ============================================================================
    # Other emails
    # ============================================================================

    # def send_email_to_user(self, user: User):
    #     try:
    #         settings = user.notification_settings
    #     except AttributeError:
    #         logger.warning(f"User {user.id} has no notification settings")
    #         return {'user_id': user.id, 'success_channels': [], 'error_channels': ['all'], 'total_sent': 0}
    #
    #     event = context.get('event', 'MysteryRun')
    #     user_result = context.get('result')
    #
    #     result = {
    #         'user_id': user.id,
    #         'success_channels': [],
    #         'error_channels': [],
    #         'total_sent': 0
    #     }
    #
    #     if settings.email_enabled and user.email:
    #
    #         email_context = {
    #             'event': event,
    #             'user_result': user_result,
    #         }
    #
    #         email_subject = f'📊 Result Received - Under Review | {event.name}'
    #         email_plain_message = render_to_string('account/email/race_notifications/result_under_review.txt',
    #                                                context=email_context)
    #         email_html_message = render_to_string('account/email/race_notifications/result_under_review.html',
    #                                               context=email_context)
    #
    #         success = self._send_email(
    #             recipient=user.email, subject=email_subject, plain_message=email_plain_message, html_message=email_html_message
    #         )
    #         if success:
    #             result['success_channels'].append('email')
    #         else:
    #             result['error_channels'].append('email')

    # ============================================================================
    # Other
    # ============================================================================

    def _prepare_race_context(self, event) -> Dict[str, Any]:
        return {
            'event': event,
            'event_name': event.name,
            'trigger_time': event.trigger_time,
            'trigger_time_formatted': event.trigger_time.strftime('%Y-%m-%d %H:%M') if event.trigger_time else 'now',
            'deadline_formatted': event.get_event_running_window_end.strftime(
                '%Y-%m-%d %H:%M') if event.get_event_running_window_end else 'in 24 hours',
            'site_url': getattr(settings, 'SITE_URL', 'https://mysteryrun.online'),
            'current_time': timezone.now(),
        }

    def _prepare_result_context(self, result, verification_status: str) -> Dict[str, Any]:
        return {
            'result': result,
            'event': result.registration.event,
            'event_name': result.registration.event.name,
            'user': result.registration.user,
            'verification_status': verification_status,
            'site_url': getattr(settings, 'SITE_URL', 'https://mysteryrun.online'),
        }


    def _create_empty_stats(self, event_id: int, start_time) -> Dict[str, Any]:
        return {
            'event_id': event_id,
            'total_participants': 0,
            'successful_notifications': 0,
            'failed_notifications': 0,
            'start_time': start_time.isoformat(),
            'end_time': timezone.now().isoformat(),
            'duration_seconds': 0
        }

    def _log_final_stats(self, results: Dict) -> None:
        success_rate = (results['successful_notifications'] / results['total_participants'] * 100) if results[
                                                                                                          'total_participants'] > 0 else 0

        logger.info(
            f"Event {results['event_id']} notifications completed: "
            f"{results['successful_notifications']}/{results['total_participants']} "
            f"participants notified ({success_rate:.1f}%)"
        )

notification_service = NotificationService()