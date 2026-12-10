from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.companies.models import Company
from apps.scraping import service
from apps.scraping.models import ScrapeBatch
from apps.sources.models import MatchingRules, Source


def test_batch_reports_attempted_and_skipped_sources(admin_client, monkeypatch):
    company = Company.objects.create(
        name="First source", website="https://first.example/"
    )
    source = Source.objects.create(company=company, career_url=company.website)
    company = Company.objects.create(
        name="Second source", website="https://second.example/"
    )
    skipped = Source.objects.create(company=company, checked_at=timezone.now())
    browser = Mock()

    def run_sources(batch, *, force, company):
        for item in (source, skipped):
            service.check_source(
                item.pk,
                MatchingRules(),
                browser,
                Mock(),
                force,
                lambda operation, *args: operation(*args),
                batch=batch,
            )

    monkeypatch.setattr(service, "run_sources", run_sources)
    monkeypatch.setattr(service, "scan", lambda *args: ({}, "empty", 1))
    service.check_sources(trigger=ScrapeBatch.Trigger.STARTUP)

    report = ScrapeBatch.objects.get()
    assert report.status == "completed" and report.finished_at
    assert dict(report.runs.values_list("source_id", "status")) == {
        source.pk: "empty",
        skipped.pk: "skipped",
    }
    response = admin_client.get(
        reverse("admin:scraping_scrapebatch_change", args=[report.pk])
    )
    assert response.status_code == 200
    assert b"First source" in response.content and b"Second source" in response.content


@pytest.mark.django_db
def test_failed_batch_preserves_error(monkeypatch):
    monkeypatch.setattr(
        service, "run_sources", Mock(side_effect=RuntimeError("Browser unavailable"))
    )
    with pytest.raises(RuntimeError, match="Browser unavailable"):
        service.check_sources()
    report = ScrapeBatch.objects.get()
    assert report.status == "failed" and report.finished_at
    assert report.error == "Browser unavailable"
