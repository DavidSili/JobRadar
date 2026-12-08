from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.companies.models import Company
from apps.jobs.models import Job
from apps.scraping.service import check_source
from apps.sources.models import MatchingRules, Source


@pytest.fixture
def source(db):
    company = Company.objects.create(name="Primer", website="https://example.com/")
    return Source.objects.create(company=company, career_url=company.website)


def make_job(source, title, days_ago=0, **fields):
    return Job.objects.create(
        source=source,
        key=title,
        title=title,
        url=source.career_url,
        first_seen=timezone.now() - timedelta(days=days_ago),
        **fields,
    )


def test_dashboard_filters_and_tracking(client, source):
    new = make_job(source, "Zulu posao", relevant=True, relevant_ivana=True)
    make_job(source, "Alfa posao", days_ago=1)
    make_job(source, "Zatvoren posao", is_active=False)

    response = client.get("/")
    assert [job.title for job in response.context["page"]] == [new.title, "Alfa posao"]
    assert response.content.count(b">new<") == 1
    assert b"job-card-personal job-card-ivana" in response.content
    assert [
        job.title for job in client.get("/", {"sort": "title"}).context["page"]
    ] == [
        "Alfa posao",
        new.title,
    ]
    assert list(client.get("/", {"new": "1", "audience": "both"}).context["page"]) == [
        new
    ]
    assert (
        list(client.get("/", {"availability": "closed"}).context["page"])[0].title
        == "Zatvoren posao"
    )

    url = reverse("job-tracking", args=[new.pk])
    assert client.get(url).status_code == 405
    assert client.post(url, {"tracking": "invalid"}).status_code == 400
    for value in ("applied", "dismissed", "untracked"):
        response = client.post(f"{url}?sort=title", {"tracking": value})
        assert response.url == "/?sort=title"
        new.refresh_from_db()
        assert new.tracking == value
        assert new in client.get("/", {"tracking": value}).context["page"]


def test_listing_availability_requires_complete_scan(source, monkeypatch):
    old = make_job(source, "Stari posao", tracking=Job.Tracking.APPLIED)
    browser = Mock()

    def run_browser(operation, *args):
        return operation(*args)

    for status, expected in [("page_limit", True), ("empty", False)]:
        monkeypatch.setattr("apps.scraping.service.scan", lambda *args: ({}, status, 1))
        check_source(source.pk, MatchingRules(), browser, Mock(), True, run_browser)
        old.refresh_from_db()
        assert old.is_active is expected
        assert old.tracking == Job.Tracking.APPLIED

    found = {old.key: {"title": old.title, "url": old.url}}
    monkeypatch.setattr("apps.scraping.service.scan", lambda *args: (found, "ok", 1))
    check_source(source.pk, MatchingRules(), browser, Mock(), True, run_browser)
    old.refresh_from_db()
    assert old.is_active and old.tracking == Job.Tracking.APPLIED


def test_expired_applications_stay_on_dashboard(client, source):
    applied = make_job(
        source, "Istekao sa prijavom", is_active=False, tracking=Job.Tracking.APPLIED
    )
    make_job(source, "Istekao bez prijave", is_active=False)

    response = client.get("/")
    assert list(response.context["page"]) == [applied]
    assert b">Istekao<" in response.content
    assert b">Aplicirao sam<" in response.content
    assert not list(client.get("/", {"availability": "active"}).context["page"])
    assert list(
        client.get("/", {"availability": "closed", "tracking": "applied"}).context[
            "page"
        ]
    ) == [applied]
