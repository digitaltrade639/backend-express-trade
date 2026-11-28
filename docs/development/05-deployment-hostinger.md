# Deployment: Hostinger VPS

The PRD names AWS "subject to the agreed hosting setup". This plan targets a **Hostinger VPS** instead. Get the client's written agreement (see `04-open-questions.md` #12). Django needs a VPS; shared or Premium web hosting is not suitable.

## Topology (single VPS, Ubuntu 22.04/24.04)
```
Internet -> nginx (80/443, Let's Encrypt)
              |- /static/, /media/  -> served from disk
              `- /                  -> gunicorn (unix socket) -> Django
PostgreSQL (localhost only)      private_media/ (resumes, not exposed)
```
No Redis or worker process. Background work uses threads (`apps/common/background.py`). Plan size: KVM 1 or 2 is enough for this site.

## One-time server setup
1. Hostinger hPanel: create the VPS (Ubuntu), add the domain's DNS **A record** for the API host (e.g. `api.<domain>`) pointing at the VPS IP.
2. Harden: non-root sudo user, SSH keys only, `ufw allow 22,80,443`, enable unattended upgrades.
3. `apt install python3-venv python3-dev libpq-dev nginx postgresql certbot python3-certbot-nginx git`
4. Create the system user and folders: `/srv/etpl/{app,venv,private_media}`, owned by `etpl`.
5. Postgres: create role `etpl` and database `etpl` (password in `.env`); listen on localhost only.
6. Clone the repo to `/srv/etpl/app`; create the venv; copy `deploy/.env.production.example` to `/srv/etpl/.env`, fill it in, `chmod 600`.
7. Install `deploy/gunicorn.service` as `/etc/systemd/system/etpl.service` (`systemctl enable --now etpl`); install `deploy/nginx.conf` into nginx and set the real hostname; run `certbot --nginx`.
8. `python manage.py createsuperuser` with `DJANGO_SETTINGS_MODULE=config.settings.prod`.
9. Allow the `etpl` user to restart the service via sudoers (`systemctl restart etpl` only).

## Scheduled job (cron, as user `etpl`)
Finish any enquiry/application emails that failed or were interrupted by a restart:
```
*/10 * * * * cd /srv/etpl/app && set -a && . /srv/etpl/.env && set +a && DJANGO_SETTINGS_MODULE=config.settings.prod /srv/etpl/venv/bin/python manage.py retry_failed_deliveries >> /var/log/etpl-retry.log 2>&1
```
Also send subscription confirmations and continue any newsletter campaign still sending:
```
*/10 * * * * cd /srv/etpl/app && set -a && . /srv/etpl/.env && set +a && DJANGO_SETTINGS_MODULE=config.settings.prod /srv/etpl/venv/bin/python manage.py process_newsletter >> /var/log/etpl-newsletter.log 2>&1
```
Set `FRONTEND_URL` and `API_BASE_URL` in `.env` (used in email links) and check the SMTP plan's sending limits before the first campaign. Set `NUM_PROXIES=1` in `.env` (already in the example) so form throttling sees real visitor IPs behind nginx. Also create `/srv/etpl/private_media` (resumes) and include it in backups.

## Every release
`git pull && deploy/deploy.sh` (installs deps, migrates, collects static, restarts).

## Backups and operations
- Nightly `pg_dump` to a dated file, plus a copy of `media/` and `private_media/`, kept off the VPS (Hostinger snapshots are a bonus, not the only backup). Test a restore once.
- Logs: `journalctl -u etpl`, `/var/log/nginx/`. Add uptime monitoring on `/health/`.
- Email: use SMTP credentials from a Hostinger mailbox, or a transactional provider. Set SPF/DKIM/DMARC on the domain so enquiry mail is not marked as spam.

## Things to check before go-live
- `DEBUG=False`, a real `SECRET_KEY`, `ALLOWED_HOSTS`, CORS/CSRF origins set to the frontend's real domains.
- `python manage.py check --deploy` is clean.
- Resumes are not reachable by URL (nginx has no route to `private_media`).
- Upload limit (`client_max_body_size`) matches the resume size cap.
- Frontend (Nuxt) hosting is decided: same VPS behind nginx (Node/PM2) or elsewhere.
