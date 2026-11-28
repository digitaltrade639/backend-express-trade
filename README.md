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

Checks: `python -m ruff check .` and `python -m pytest` (see Tests below).
Settings modules: `config.settings.{dev,prod,test}`. API docs at `/api/v1/docs/`.

## Email in development
Mailpit catches every outgoing email in a local inbox (web UI: http://localhost:8025).
```
docker run -d --name etpl_mailpit -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 axllent/mailpit   # or: docker compose up mailpit
```
`.env` points Django at it (`EMAIL_BACKEND=...smtp.EmailBackend`, `EMAIL_HOST=localhost`, `EMAIL_PORT=1025`); restart `runserver` after changing `.env`. Check the setup with `python manage.py send_test_email you@example.com`. Without Mailpit running, set `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` to print emails in the terminal instead.

## Tests
All tests live in `tests/`, grouped by app (they never sit inside `apps/`):
```
tests/
  conftest.py           fixtures shared by every app (site settings, product, post helper, ...)
  helpers.py            data builders shared by several test packages
  accounts/  catalog/  careers/  common/  content/  enquiries/  newsletter/  visitors/
  acceptance/           end-to-end walkthroughs of the PRD section 14 checklist (span several apps)
```
```bash
python -m pytest -q                         # everything
python -m pytest -q tests/newsletter        # one app
python -m pytest -q tests/enquiries/test_meetings.py::test_instant_request_is_urgent_and_ignores_time
python -m pytest -q -k "unsubscribe"        # by name
```
`tests/<app>/conftest.py` holds fixtures that only that app needs and may override the shared ones. Tests use `config.settings.test` (in-memory email, no real SMTP, independent of your `.env`). Put a new app's tests in `tests/<app>/test_*.py` with an `__init__.py` in the folder.

## Live Google Meet link
A visitor who asks for an instant Meet call (or picks Google Meet on a product enquiry without a time) gets a `meeting.token` in the response and polls `GET /api/v1/meetings/<token>/status/` until staff paste the link into the admin's **Meeting desk** (Enquiries > Meeting requests > Meeting desk). No Google API is used. See `docs/development/09-live-meet-link.md` (kept locally) for the frontend contract and the staff guide.

## API reference
Every response uses one format: `{"status": "success", "message": "...", "data": ...}` or `{"status": "error", "message": "...", "errors": ...}` (see `apps/common/api.py`). Interactive docs with request/response examples for every endpoint: `/api/v1/docs/` (development and staging). The examples live in `apps/common/api_examples.py` and `tests/common/test_api_contract.py` fails if an endpoint stops matching its example. A written reference is kept in `docs/development/11-api-reference.md` (local, not in the repository).
