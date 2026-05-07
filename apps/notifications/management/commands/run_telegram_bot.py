from django.core.management.base import BaseCommand
from django.conf import settings
from ...telegram_bot import MysteryRunTelegramBot
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Run Telegram bot'

    def add_arguments(self, parser):
        parser.add_argument(
            '--polling',
            action='store_true',
            help='Run bot in polling mode',
        )

    def handle(self, *args, **options):
        if not hasattr(settings, 'TELEGRAM_BOT_TOKEN') or not settings.TELEGRAM_BOT_TOKEN:
            self.stdout.write(
                self.style.ERROR('TELEGRAM_BOT_TOKEN not found in settings')
            )
            return

        bot = MysteryRunTelegramBot()

        try:
            if options['polling']:
                self.stdout.write(
                    self.style.SUCCESS('Starting Telegram bot in polling mode...')
                )
                bot.run_polling()
            else:
                self.stdout.write(
                    self.style.SUCCESS('Telegram bot initialized')
                )
        except KeyboardInterrupt:
            self.stdout.write(
                self.style.WARNING('Stopping Telegram bot...')
            )
            bot.stop()
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'Error running bot: {e}')
            )