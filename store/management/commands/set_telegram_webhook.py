import os
import telebot
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Register the Telegram bot webhook URL."

    def handle(self, *args, **options):
        url = os.environ.get("TELEGRAM_WEBHOOK_URL", "").strip()
        if not settings.TELEGRAM_BOT_TOKEN:
            raise CommandError("TELEGRAM_BOT_TOKEN is missing.")
        if not url.startswith("https://"):
            raise CommandError("Set TELEGRAM_WEBHOOK_URL to the full HTTPS /telegram/webhook/ URL.")
        secret = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")
        if secret and (len(secret) < 1 or len(secret) > 256):
            raise CommandError("TELEGRAM_WEBHOOK_SECRET must be 1-256 characters.")
        bot = telebot.TeleBot(settings.TELEGRAM_BOT_TOKEN)
        result = bot.set_webhook(
            url=url,
            secret_token=secret or None,
            allowed_updates=["message", "callback_query"],
        )
        if result:
            self.stdout.write(self.style.SUCCESS(f"Webhook registered: {url}"))
        else:
            raise CommandError("Telegram did not confirm webhook registration.")
