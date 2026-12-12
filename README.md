# PISITH STORE — Django + Telegram Webhook

## Local setup
1. Python 3.11+ recommended.
2. Create and activate a virtual environment.
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and fill in your own values.
5. Run `python manage.py migrate`
6. Start locally: `python manage.py runserver`

## Vercel environment variables
Set these in Vercel Project → Settings → Environment Variables:
- `DJANGO_SECRET_KEY`: long random secret
- `DJANGO_DEBUG`: `False`
- `DJANGO_ALLOWED_HOSTS`: `.vercel.app,localhost,127.0.0.1`
- `CSRF_TRUSTED_ORIGINS`: your exact site URL, e.g. `https://pisithstore.vercel.app`
- `DATABASE_URL`: Neon PostgreSQL connection string
- `TELEGRAM_BOT_TOKEN`: Telegram bot token (keep private)
- `TELEGRAM_ADMIN_ID`: your numeric Telegram user ID
- `TELEGRAM_USERNAME`: Telegram username without @ (optional)
- `TELEGRAM_WEBHOOK_SECRET`: random secret string used to verify Telegram requests
- `TELEGRAM_WEBHOOK_URL`: `https://YOUR-DOMAIN.vercel.app/telegram/webhook/`

Then deploy the project and run migrations against the production database:
`python manage.py migrate`

## Register the webhook (one time)
After deployment and after setting the variables above, run:
`python manage.py set_telegram_webhook`

The endpoint is:
`POST https://YOUR-DOMAIN.vercel.app/telegram/webhook/`

Do not run `python manage.py runbot` at the same time as the webhook. The webhook version uses the database model `TelegramBotState` for multi-step flows, so it does not rely on process memory.

## Important media limitation
The project currently uses Django local `FileSystemStorage` for product and banner images. Vercel's filesystem is ephemeral, so images uploaded through Telegram may disappear after a new deployment or function instance. Configure persistent object storage (for example Cloudinary or S3-compatible storage) before relying on product/banner image uploads in production. Database records and bot conversation state are stored in PostgreSQL.

## Security
Never commit `.env`, bot tokens, database passwords, or `db.sqlite3`. The local `.env` file is intentionally not included in this ZIP. If a bot token was ever committed to a public repository, revoke it with BotFather and create a new one.
