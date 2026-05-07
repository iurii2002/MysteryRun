# MysteryRun
MysteryRun

DEPLOY PROCESS
- Change DEBUG=FALSE in settings
- Change Gmail options to new IP - https://console.cloud.google.com/
- Create DB with backup


REGISTER STRAVA WEBHOOK
~ python register_webhook.py

START APPLICATION
- python manage.py run_telegram_bot --polling
- celery -A mysteryrun worker -l INFO
- celery -A mysteryrun beat --loglevel=info

