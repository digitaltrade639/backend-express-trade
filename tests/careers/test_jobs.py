import pytest

from apps.careers.models import CareerApplication, JobOpening

pytestmark = pytest.mark.django_db
APPLY = "/api/v1/careers/apply/"
JOBS = "/api/v1/careers/jobs/"


def form(resume, **extra):
    return {"name": "Meera", "email": "meera@example.com", "phone": "9876543210",
            "message": "Hire me", "resume": resume, **extra}


def test_list_and_detail_show_only_active_jobs(client):
    JobOpening.objects.create(title="Sales Executive", location="Mumbai")
    JobOpening.objects.create(title="Hidden Role", is_active=False)
    res = client.get(JOBS)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "success"
    assert [j["slug"] for j in body["data"]] == ["sales-executive"]
    assert client.get(f"{JOBS}sales-executive/").json()["data"]["title"] == "Sales Executive"
    assert client.get(f"{JOBS}hidden-role/").status_code == 404


def test_slug_is_unique():
    a = JobOpening.objects.create(title="Analyst")
    b = JobOpening.objects.create(title="Analyst")
    assert a.slug == "analyst" and b.slug == "analyst-2"


def test_apply_for_job_stores_link_and_title(post, site_setting, pdf):
    job = JobOpening.objects.create(title="Sales Executive")
    assert post(APPLY, form(pdf, job=job.slug)).status_code == 201
    app = CareerApplication.objects.get()
    assert app.job == job and app.job_title == "Sales Executive"


def test_apply_for_inactive_or_unknown_job_rejected(post, site_setting, pdf):
    JobOpening.objects.create(title="Closed", is_active=False)
    assert post(APPLY, form(pdf, job="closed")).status_code == 400
    assert post(APPLY, form(pdf, job="nope")).status_code == 400


def test_general_application_still_works(post, site_setting, pdf):
    assert post(APPLY, form(pdf)).status_code == 201
    assert CareerApplication.objects.get().job is None


def test_same_email_cannot_reapply_within_a_day(post, site_setting, pdf):
    assert post(APPLY, form(pdf)).status_code == 201
    pdf.seek(0)
    assert post(APPLY, form(pdf)).status_code == 400
    assert CareerApplication.objects.count() == 1


def test_apply_has_its_own_strict_throttle(post, site_setting, pdf, settings):
    from rest_framework.throttling import ScopedRateThrottle

    ScopedRateThrottle.THROTTLE_RATES = {**ScopedRateThrottle.THROTTLE_RATES, "careers": "2/hour"}
    try:
        for i in range(2):
            pdf.seek(0)
            assert post(APPLY, form(pdf, email=f"a{i}@example.com")).status_code == 201
        pdf.seek(0)
        assert post(APPLY, form(pdf, email="a9@example.com")).status_code == 429
    finally:
        ScopedRateThrottle.THROTTLE_RATES["careers"] = "1000/hour"
