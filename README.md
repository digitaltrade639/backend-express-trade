# backend-express-trade

Django + DRF backend for the Express Tradecom website revamp. Planning docs: `docs/development/`.

## Local setup
```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # set SECRET_KEY, DATABASE_URL
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Or `docker compose up` (Postgres, web).

Checks: `python -m ruff check .` and `python -m pytest`.
Settings modules: `config.settings.{dev,prod,test}`. API docs at `/api/v1/docs/`.
