import logging
import asyncio
from telegram import Update, Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import NetworkError, TelegramError, TimedOut, BadRequest
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.db import connection
from django.core.cache import cache
from asgiref.sync import sync_to_async
from .models import NotificationSettings

User = get_user_model()
logger = logging.getLogger(__name__)

def get_status_emoji(status):
    """Get emoji for event status."""
    emoji_map = {
        'running': '🏃‍♂️',      # Running person
        'waiting': '⏳',        # Hourglass
        'upcoming': '📅',       # Calendar
        'finished': '✅',       # Check mark
        'cancelled': '❌',      # X mark
        'n/a': '❓',           # Question mark
    }
    return emoji_map.get(status, '❓')

class MysteryRunTelegramBot:
    def __init__(self):
        self.application = (
            Application.builder()
            .token(settings.TELEGRAM_BOT_TOKEN)
            .connect_timeout(30)
            .read_timeout(30)
            .write_timeout(30)
            .pool_timeout(30)
            .get_updates_connect_timeout(30)
            .get_updates_read_timeout(30)
            .get_updates_write_timeout(30)
            .get_updates_pool_timeout(30)
            .build()
        )
        self.setup_handlers()

        self.consecutive_failures = 0
        self.max_failures = 10
        self.base_delay = 5
        self.max_delay = 300
        self.is_running = False

    def setup_handlers(self):
        """Setup command handlers"""
        self.application.add_handler(CommandHandler("start", self.start_command))
        self.application.add_handler(CommandHandler("help", self.help_command))
        self.application.add_handler(CommandHandler("status", self.status_command))
        self.application.add_handler(CommandHandler("events", self.events_command))
        self.application.add_handler(CommandHandler("disconnect", self.disconnect_command))
        self.application.add_handler(CommandHandler("support", self.support_command))

        disconnect_callback_handler = CallbackQueryHandler(
            self.handle_disconnect_callback,
            pattern=r"^disconnect_(confirm|cancel)_\d+$"
        )
        self.application.add_handler(disconnect_callback_handler)
        self.application.add_error_handler(self.error_handler)

    async def error_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        error = context.error

        logger.error(f"Telegram bot error: {error}", exc_info=error)

        if isinstance(error, (NetworkError, TimedOut)):
            self.consecutive_failures += 1
            logger.warning(f"Network/Timeout error in Telegram bot (failure #{self.consecutive_failures}): {error}")

            # If we've had too many consecutive failures, we'll let the main loop handle restart
            if self.consecutive_failures >= self.max_failures:
                logger.error(
                    f"Too many consecutive failures ({self.consecutive_failures}), stopping current polling session")
                # Don't return here, let it bubble up to stop the current polling
                raise error

            return

        elif isinstance(error, BadRequest):
            logger.error(f"Bad request to Telegram API: {error}")
            if update and update.effective_message:
                try:
                    await update.effective_message.reply_text(
                        "❌ Sorry, something went wrong. Please try again.",
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    logger.error(f"Failed to send error message: {e}")
            return

        elif isinstance(error, TelegramError):
            logger.error(f"General Telegram error: {error}")
            self.consecutive_failures += 1
            return

        else:
            logger.critical(f"Unexpected error in Telegram bot: {error}", exc_info=error)

            if hasattr(settings, 'ADMIN_TELEGRAM_CHAT_ID'):
                try:
                    bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
                    await bot.send_message(
                        chat_id=settings.ADMIN_TELEGRAM_CHAT_ID,
                        text=f"🚨 Critical bot error: {str(error)[:200]}..."
                    )
                except Exception:
                    pass

    def calculate_backoff_delay(self):
        """Calculate delay for exponential backoff"""
        delay = min(self.base_delay * (2 ** self.consecutive_failures), self.max_delay)
        return delay

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):

        # Connect Telegram chat to Django user
        telegram_chat_id = update.effective_chat.id

        # Check if this chat_id is already connected to any user
        def get_existing_user():
            connection.ensure_connection()
            return NotificationSettings.objects.filter(
                    telegram_chat_id=telegram_chat_id
                ).select_related('user').first()

        existing = await sync_to_async(get_existing_user)()

        if existing:
            logger.info(f"Chat ID {telegram_chat_id} already connected to user {existing.user.id}")
            message = f"""
✅ **You're already connected!**

Your TelegramAccount is already linked to MysteryRun account ({existing.user.email}).

If you want to reconnect use /disconnect first

Use /help to see all available commands.

"""
        else:

            args = context.args

            if args:
                token = args[0]

                user_id = await sync_to_async(cache.get)(f"tg_connect_{token}")

                if user_id:
                    user = await sync_to_async(User.objects.get)(id=user_id)

                    # Get or create notification settings for current user
                    notification_settings, created = await sync_to_async(
                        lambda: NotificationSettings.objects.get_or_create(
                            user=user
                        )
                    )()

                    # Update Telegram settings
                    notification_settings.telegram_chat_id = telegram_chat_id
                    notification_settings.telegram_enabled = True
                    await sync_to_async(notification_settings.save)()

                    logger.info(f"User {user.id} successfully connected Telegram (chat_id: {telegram_chat_id})")

                    await sync_to_async(cache.delete)(f"tg_connect_{token}")

                    message = f"""
**You're connected!**
                    
🏃‍♂️ **Welcome to MysteryRun!**

I'm your personal running notification assistant. I'll keep you informed about:

⚡ **Race Start Alerts** - When your mystery race begins
📊 **Result Updates** - Verification status of your submissions  
🎯 **Event News** - Registration confirmations and important updates
Use /help to see all available commands.
                """

                else:
                    message = '❌ Invalid or expired connection link. Please get a new link from the MysteryRun website.'
            else:
                message =  '👋 Welcome to MysteryRun Bot!\n\nPlease connect your account through the [MysteryRun](https://mysteryrun.online/accounts/notifications/) website to get started.'

        await update.message.reply_text(message, parse_mode='Markdown')

    async def status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /status command"""
        chat_id = str(update.effective_chat.id)

        def get_notification_settings():
            # Ensure fresh connection
            connection.ensure_connection()
            return NotificationSettings.objects.filter(
                telegram_chat_id=chat_id
            ).select_related('user').first()

        notification_settings = await sync_to_async(get_notification_settings)()

        if not notification_settings:
            message = "❌ **Account Not Linked**\n\nPlease connect your account through the [MysteryRun](https://mysteryrun.online/accounts/notifications/) website to get started."
        else:
            user = notification_settings.user

            registrations = await sync_to_async(
                lambda: list(user.eventregistration_set.select_related('event').all())
            )()

            active_events_count = sum(1 for reg in registrations if reg.event.status == 'waiting')
            upcoming_events_count = sum(1 for reg in registrations if reg.event.status == 'upcoming')
            completed_events_count = sum(1 for reg in registrations if reg.event.status == 'finished')

            telegram_status = "✅ Enabled" if notification_settings.telegram_enabled else "❌ Disabled"
            email_status = "✅ Enabled" if notification_settings.email_enabled else "❌ Disabled"
            whatsapp_status = "✅ Enabled" if notification_settings.whatsapp_enabled and notification_settings.phone_number else "❌ Disabled"

            message = f"""
📊 *Your MysteryRun Status*

✅ *Account:* Connected as {user.email}
🔔 *Telegram Notifications:* {telegram_status}
📧 *Email Notifications:* {email_status}
📧 *Whatsapp Notifications:* {whatsapp_status}

🏃‍♂️ *Active Events:* {active_events_count}
📅 *Upcoming Events:* {upcoming_events_count}  
🏆 *Completed Events:* {completed_events_count}

📱 *Manage settings:* mysteryrun.online/accounts/notifications
📋 *View events:* mysteryrun.online/events

Last updated: {notification_settings.updated_at.strftime('%Y-%m-%d %H:%M')}
            """

        await update.message.reply_text(message, parse_mode='Markdown')

    async def events_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /events command"""
        chat_id = str(update.effective_chat.id)

        def get_notification_settings():
            # Ensure fresh connection
            connection.ensure_connection()
            return NotificationSettings.objects.filter(
                telegram_chat_id=chat_id
            ).select_related('user').first()

        notification_settings = await sync_to_async(get_notification_settings)()

        if not notification_settings:
            message = "❌ **Account Not Linked**\n\nPlease connect your account through the [MysteryRun](https://mysteryrun.online/accounts/notifications/) website to get started."
        else:
            user = notification_settings.user

            # Load all data at once including the fields we'll need
            active_registrations = await sync_to_async(
                lambda: [
                    {
                        'event_name': reg.event.name,
                        'event_status': reg.event.status,
                        'distance': reg.distance,
                    }
                    for reg in user.eventregistration_set.select_related('event').all()
                    if reg.event.status in ['running', 'waiting', 'upcoming']
                ]
            )()

            if not active_registrations:
                message = """📅 **Your Events**

    No active events found.

    🏃‍♂️ Ready for more? Find events: mysteryrun.online/events"""
            else:
                # Define status emojis
                status_emojis = {
                    'running': '🔴',
                    'waiting': '⚡',
                    'upcoming': '📆'
                }

                # Format each registration
                event_list = []
                for reg_data in active_registrations:
                    status_emoji = status_emojis.get(reg_data['event_status'], '📅')
                    event_list.append(f"{status_emoji} **{reg_data['event_name']}** - {reg_data['distance']}")

                message = f"""📅 **Your Events**

{chr(10).join(event_list)}

📱 View full details: mysteryrun.online/events/my\\_events
🏃‍♂️ Ready for more? Find events: mysteryrun.online/events """

        await update.message.reply_text(message, parse_mode='Markdown')

    async def disconnect_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /disconnect command"""
        chat_id = str(update.effective_chat.id)

        def get_notification_settings():
            # Ensure fresh connection
            connection.ensure_connection()
            return NotificationSettings.objects.filter(
                telegram_chat_id=chat_id
            ).select_related('user').first()

        notification_settings = await sync_to_async(get_notification_settings)()

        if not notification_settings:
            message = "❌ **No Connection Found**\n\nYour Telegram wasn't connected to begin with."
            await update.message.reply_text(message, parse_mode='Markdown')
            return

        # Create confirmation keyboard
        keyboard = [
            [
                InlineKeyboardButton("✅ Yes, disconnect", callback_data=f"disconnect_confirm_{chat_id}"),
                InlineKeyboardButton("❌ Cancel", callback_data=f"disconnect_cancel_{chat_id}")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        message = (
            "⚠️ **Confirm Telegram Disconnection**\n\n"
            "Are you sure you want to disconnect your Telegram from MysteryRun?\n\n"
            "You will no longer receive notifications through Telegram, but other notification methods will remain active."
        )

        await update.message.reply_text(
            message,
            parse_mode='Markdown',
            reply_markup=reply_markup
        )

    async def handle_disconnect_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle disconnect confirmation callback"""
        query = update.callback_query
        await query.answer()  # Acknowledge the callback query

        callback_data = query.data
        chat_id = str(update.effective_chat.id)

        if callback_data.startswith("disconnect_confirm_"):
            # Extract chat_id from callback data for verification
            callback_chat_id = callback_data.replace("disconnect_confirm_", "")

            # Verify the chat_id matches (security check)
            if callback_chat_id != chat_id:
                await query.edit_message_text(
                    "❌ **Error**\n\nSecurity verification failed.",
                    parse_mode='Markdown'
                )
                return

            # Proceed with disconnection
            def get_notification_settings():
                # Ensure fresh connection
                connection.ensure_connection()
                return NotificationSettings.objects.filter(
                    telegram_chat_id=chat_id
                ).select_related('user').first()

            notification_settings = await sync_to_async(get_notification_settings)()

            if notification_settings:
                await sync_to_async(self._disconnect_telegram)(notification_settings)
                message = (
                    "✅ **Telegram Disconnected Successfully**\n\n"
                    "Your Telegram has been unlinked from MysteryRun. "
                    "Other notification settings remain unchanged.\n\n"
                    "You can reconnect anytime by visiting your profile settings."
                )
            else:
                message = "❌ **Connection Not Found**\n\nNo active Telegram connection found."

        elif callback_data.startswith("disconnect_cancel_"):
            message = (
                "✅ **Disconnection Cancelled**\n\n"
                "Your Telegram remains connected to MysteryRun."
            )

        else:
            message = "❌ **Invalid Action**\n\nUnknown callback received."

        # Edit the original message to show the result
        await query.edit_message_text(message, parse_mode='Markdown')

    def _disconnect_telegram(self, notification_settings):
        """Helper to disconnect telegram (sync function)"""
        notification_settings.telegram_enabled = False
        notification_settings.telegram_chat_id = None
        notification_settings.save()

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command"""
        message = """
🤖 **MysteryRun Bot Commands**

🏃‍♂️ **Main Commands:**
/start - Connect your MysteryRun account
/status - View your notification settings
/events - See your registered events

⚙️ **Settings:**
/disconnect - Unlink your Telegram

💬 **Support:**
/support - Contact MysteryRun support

**Questions?** Visit mysteryrun.online/faq

Ready for your next mystery journey? 🚀
        """
        await update.message.reply_text(message, parse_mode='Markdown')

    async def support_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /support command"""
        message = """
💬 **MysteryRun Support**

Need help? We're here for you!

📧 **Email:** mymysteryrun@gmail.com
🌐 **Website:** mysteryrun.online/faq

**Common Issues:**
• Connection problems: /start to reconnect
• Missing notifications: Check /status
• Event questions: See mysteryrun.online/faq

**Response time:** Usually within 24 hours

We're here to help make your running journey amazing! 🏃‍♂️⚡
        """
        await update.message.reply_text(message, parse_mode='Markdown')

    def run_polling(self):
        """Run bot in polling mode with automatic reconnection"""
        logger.info("Starting Telegram bot with auto-reconnect...")
        self.is_running = True

        while self.is_running:
            try:
                logger.info("Starting polling session...")
                self.application.run_polling(stop_signals=None)  # Don't stop on signals, we handle it ourselves

                # If we get here, polling stopped without exception
                logger.info("Polling stopped normally")
                break

            except Exception as e:
                self.consecutive_failures += 1
                delay = self.calculate_backoff_delay()

                logger.error(f"Bot polling failed (attempt {self.consecutive_failures}): {e}", exc_info=e)

                if self.consecutive_failures >= self.max_failures:
                    logger.critical(f"Maximum consecutive failures ({self.max_failures}) reached. Stopping bot.")
                    break

                if not self.is_running:
                    logger.info("Bot stop requested, not reconnecting")
                    break

                logger.info(f"Reconnecting in {delay} seconds...")
                time.sleep(delay)

                # Reset the application for clean restart
                try:
                    self.application.stop()
                    self.application.shutdown()
                except Exception as shutdown_error:
                    logger.warning(f"Error during shutdown: {shutdown_error}")

                # Create new application instance
                self.application = (
                    Application.builder()
                    .token(settings.TELEGRAM_BOT_TOKEN)
                    .connect_timeout(30)
                    .read_timeout(30)
                    .write_timeout(30)
                    .pool_timeout(30)
                    .get_updates_connect_timeout(30)
                    .get_updates_read_timeout(30)
                    .get_updates_write_timeout(30)
                    .get_updates_pool_timeout(30)
                    .build()
                )
                self.setup_handlers()

                logger.info(f"Attempting reconnection (failure #{self.consecutive_failures})")

        logger.info("Telegram bot polling stopped")

    def stop(self):
        """Stop the bot gracefully"""
        logger.info("Stopping Telegram bot...")
        self.is_running = False
        try:
            self.application.stop()
        except Exception as e:
            logger.error(f"Error stopping bot: {e}", exc_info=e)

    def reset_failure_count(self):
        """Reset consecutive failure count (call this on successful operation)"""
        if self.consecutive_failures > 0:
            logger.info(f"Resetting failure count (was {self.consecutive_failures})")
            self.consecutive_failures = 0