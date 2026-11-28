"""Guards for the Render Blueprint: mistakes here only show up after a deploy."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def render_service():
    return yaml.safe_load((ROOT / "render.yaml").read_text())["services"][0]


def test_start_command_logs_every_request_and_errors_to_the_render_log():
    cmd = render_service()["startCommand"]
    assert cmd.startswith("gunicorn config.wsgi:application")
    # without these a 500 leaves no request line in the Render log
    for flag in ("--access-logfile -", "--error-logfile -", "--capture-output"):
        assert flag in cmd, flag
    assert "--bind 0.0.0.0:$PORT" in cmd  # Render tells the app which port to use


def test_blueprint_has_what_render_needs_to_start_and_check_the_app():
    svc = render_service()
    assert svc["buildCommand"] == "./render-build.sh" and svc["healthCheckPath"] == "/health/"
    keys = {e["key"]: e for e in svc["envVars"]}
    assert keys["DJANGO_SETTINGS_MODULE"]["value"] == "config.settings.staging"
    assert keys["SECRET_KEY"].get("generateValue") is True  # never a fixed value in the repo
    assert keys["DATABASE_URL"]["fromDatabase"]["property"] == "connectionString"
    for secret in ("DJANGO_SUPERUSER_PASSWORD", "DJANGO_SUPERUSER_EMAIL", "FRONTEND_URL"):
        assert keys[secret].get("sync") is False and "value" not in keys[secret]  # asked for, not stored


def test_the_build_script_installs_and_then_prepares_the_app():
    script = ROOT / "render-build.sh"
    assert script.stat().st_mode & 0o111, "render-build.sh must be executable"
    text = script.read_text()
    assert "pip install -r requirements.txt" in text and "./deploy/bootstrap.sh" in text and "errexit" in text


def test_bootstrap_runs_migrations_static_files_and_creates_the_admin_once():
    script = ROOT / "deploy/bootstrap.sh"
    assert script.stat().st_mode & 0o111, "deploy/bootstrap.sh must be executable"
    text = script.read_text()
    assert "errexit" in text
    assert "migrate --noinput" in text and "collectstatic --noinput" in text and "seed_categories" in text
    assert "createsuperuser --noinput" in text and "already exists" in text  # idempotent: never resets a password
    assert text.index("collectstatic") < text.index("migrate") < text.index("createsuperuser")


# ---- Docker: a service created from the Dockerfile (Render's "Docker" runtime) must work too -------------

def test_the_docker_image_prepares_the_database_before_serving_and_defaults_to_safe_settings():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert 'ENTRYPOINT ["./docker-entrypoint.sh"]' in dockerfile
    # never the dev settings by default: DEBUG=True would show tracebacks to the public
    assert "ENV DJANGO_SETTINGS_MODULE=config.settings.staging" in dockerfile
    assert "config.settings.dev" not in dockerfile
    for flag in ("--access-logfile -", "--error-logfile -", "--capture-output", "${PORT:-8000}"):
        assert flag in dockerfile, flag

    entrypoint = ROOT / "docker-entrypoint.sh"
    assert entrypoint.stat().st_mode & 0o111
    text = entrypoint.read_text()
    assert "./deploy/bootstrap.sh" in text and 'exec "$@"' in text and "errexit" in text


def test_compose_keeps_using_the_dev_settings_locally():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert compose["services"]["web"]["environment"]["DJANGO_SETTINGS_MODULE"] == "config.settings.dev"
