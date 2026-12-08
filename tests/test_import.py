import json

import pytest
from django.core.management import call_command

from apps.jobs.models import Job
from apps.sources.models import Source


@pytest.mark.django_db
def test_import_and_filters(client, tmp_path):
    url = "https://example.com/jobs/1"
    source = {"name": "Primer", "website": "https://example.com/", "headed": True}
    (tmp_path / "companies.json").write_text(
        json.dumps(
            {
                "sites": [source],
                "settings": {"match": "Python", "match_ivana": "Illustrator"},
            }
        ),
        encoding="utf-8",
    )
    folder = tmp_path / "data" / "careers"
    folder.mkdir(parents=True)
    (folder / "careers_2026-12-07_23-59-00_000001.json").write_text(
        json.dumps(
            {
                "checked_at": "2026-12-07T23:59:00+01:00",
                "new_jobs": [{"title": "Illustrator", "url": url, "company": "Primer"}],
            }
        ),
        encoding="utf-8",
    )
    (folder / "registry.json").write_text(
        json.dumps(
            {
                source["website"]: {
                    "seen_jobs": {
                        url: {"url": url, "title": "Illustrator", "body": "Opis"}
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    call_command("import_legacy", tmp_path)
    call_command("import_legacy", tmp_path)

    assert Source.objects.get().options == source
    assert Job.objects.get().body == "Opis"
    assert (
        client.get("/api/jobs/", {"date": "2026-12-07", "audience": "ivana"}).json()[
            "count"
        ]
        == 1
    )
    assert client.get("/api/jobs/", {"audience": "me"}).json()["count"] == 0
    response = client.get("/", {"q": "Primer"}, headers={"HX-Request": "true"})
    assert b'id="results"' in response.content and b"Illustrator" in response.content
