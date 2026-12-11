# PISITH STORE — Django

## Local development
1. Python 3.11+ recommended.
2. `python -m venv .venv` then activate it.
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and fill in your own values.
5. `python manage.py migrate`
6. `python manage.py createsuperuser`
7. `python manage.py runserver`

Telegram bot (run on a separate always-on worker/server):
`python manage.py runbot`

## Vercel deployment notes
This repository includes a Vercel Python Function entry point (`api/index.py`) and `vercel.json`.

In Vercel, import the GitHub repository and add these Environment Variables:
- `DJANGO_SECRET_KEY`: a long random secret
- `DJANGO_DEBUG`: `False`
- `DJANGO_ALLOWED_HOSTS`: `.vercel.app`
- `CSRF_TRUSTED_ORIGINS`: your exact URL, e.g. `https://your-project.vercel.app`
- `DATABASE_URL`: a managed PostgreSQL connection string (Neon or another provider)
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ADMIN_ID`, `TELEGRAM_USERNAME`

Run database migrations against the production database before using the site:
`python manage.py migrate`

Important limitations:
- Vercel Functions are not an always-on Django server. Do not run the Telegram polling bot on Vercel; host `python manage.py runbot` separately on an always-on worker.
- Vercel's filesystem is ephemeral. SQLite data and uploaded product/banner images are not durable there. Use PostgreSQL for data and object storage (S3-compatible storage or Cloudinary) for uploads. The current project still uses local media storage, so image uploads need external storage configuration before production.
- The original local SQLite database is intentionally excluded from Git. Migrate and import product data into PostgreSQL, and upload media to persistent storage.
- Static assets are served through WhiteNoise/collected static files. Run `python manage.py collectstatic --noinput` as part of your deployment build if needed.

## Security
Never commit `.env`, bot tokens, database passwords, or `db.sqlite3`. If a Telegram token was ever committed or shared, revoke it with BotFather and create a new token.
