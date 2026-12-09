from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.companies.models import Company
from apps.jobs.models import Job
from apps.scraping.service import check_source
from apps.sources.models import MatchingRules, Person, Source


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
    ivana = Person.objects.create(name="Ivana", slug="ivana")
    new = make_job(source, "Zulu posao", relevant=True)
    new.relevant_people.add(ivana)
    make_job(source, "Alfa posao", days_ago=1)
    make_job(source, "Zatvoren posao", is_active=False)

    response = client.get("/")
    assert [job.title for job in response.context["page"]] == [new.title, "Alfa posao"]
    assert response.content.count(b">new<") == 1
    assert b"job-card-personal job-card-extra" in response.content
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
        list(client.get("/", {"tab": "expired"}).context["page"])[0].title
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
        dashboard = client.get("/").context
        if value == "applied":
            assert new in client.get("/", {"tab": "applied"}).context["page"]
            assert new not in dashboard["page"]
        elif value == "dismissed":
            assert new not in dashboard["page"]
            assert new in client.get("/", {"show_hidden": "1"}).context["page"]
        else:
            assert new in dashboard["page"]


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

    assert not list(client.get("/").context["page"])
    response = client.get("/", {"tab": "applied"})
    assert list(response.context["page"]) == [applied]
    assert b">Istekao<" in response.content
    assert b">Aplicirao sam<" in response.content
    assert not list(
        client.get("/", {"tab": "applied", "availability": "active"}).context["page"]
    )
    assert list(
        client.get("/", {"tab": "applied", "availability": "closed"}).context["page"]
    ) == [applied]
    assert [
        job.title for job in client.get("/", {"tab": "expired"}).context["page"]
    ] == ["Istekao bez prijave"]


def test_scraped_description_preserves_safe_markup(client, source):
    from bs4 import BeautifulSoup

    from apps.scraping.browser import selected_jobs

    listing = BeautifulSoup(
        """
        <article><h2>Python Developer</h2><a class="posting" href="/jobs/1">Job</a>
        <div class="description"><h3>Requirements</h3><strong>Python</strong>
        <em>Remote</em><ul><li>Testing</li></ul>
        <table><tr><th>Office</th><td>Belgrade</td></tr></table>
        <a href="../benefits">Benefits</a>
        <a href="javascript:alert(1)" onclick="alert(1)">Unsafe</a>
        <span hx-get="/unexpected" style="display:none">Safe text</span>
        <script>alert(2)</script><iframe src="/unexpected"></iframe></div></article>
        """,
        "html.parser",
    )
    scraped = selected_jobs(
        "https://example.com/openings/",
        listing,
        {
            "listing": {
                "items": "article",
                "title": "h2",
                "link": ".posting",
                "body": ".description",
            }
        },
    )
    description = scraped["https://example.com/jobs/1"]
    make_job(
        source,
        "Python Developer",
        body=description["body"],
        body_html=description["body_html"],
    )
    make_job(source, "Legacy job", body="<strong>Original text</strong>")

    assert "Python" in description["body"] and "alert" not in description["body"]
    response = client.get("/")
    rendered = BeautifulSoup(response.content, "html.parser")
    rich = rendered.select_one(".job-description:has(h3)")
    assert rich.h3.get_text() == "Requirements"
    assert rich.strong.get_text() == "Python"
    assert rich.em.get_text() == "Remote"
    assert rich.li.get_text() == "Testing"
    assert rich.table.td.get_text() == "Belgrade"
    assert rich.find("a", string="Benefits")["href"] == "https://example.com/benefits"
    assert not rich.find("a", string="Unsafe").has_attr("href")
    assert not rich.select("script, iframe, [onclick], [hx-get], [style]")
    assert b"&lt;strong&gt;Original text&lt;/strong&gt;" in response.content


def test_default_sort_prioritizes_both_audiences(client, source):
    personal = make_job(source, "Personal", days_ago=2, relevant=True)
    profile = Person.objects.create(name="Ivana", slug="ivana")
    ivana = make_job(source, "Ivana", days_ago=1)
    ivana.relevant_people.add(profile)
    other = make_job(source, "Newer", days_ago=0)

    assert list(client.get("/").context["page"]) == [ivana, personal, other]
    assert list(client.get("/", {"sort": "newest"}).context["page"]) == [
        other,
        ivana,
        personal,
    ]


def test_multiple_checkbox_filters(client, source):
    other_company = Company.objects.create(
        name="Drugi", website="https://other.example/"
    )
    other_source = Source.objects.create(company=other_company)
    personal = make_job(
        source, "Personal role", tracking=Job.Tracking.APPLIED, relevant=True
    )
    ivana = make_job(
        other_source,
        "Ivana role",
        tracking=Job.Tracking.DISMISSED,
        is_active=False,
    )
    ivana.relevant_people.add(Person.objects.create(name="Ivana", slug="ivana"))
    ivana.relevant_people.add(Person.objects.create(name="Ana", slug="ana"))
    make_job(source, "Unmatched role", tracking=Job.Tracking.APPLIED)
    response = client.get(
        "/",
        {
            "company": [source.company_id, other_company.pk],
            "audience": ["me", "person-ivana", "person-ana"],
            "tab": "expired",
            "show_hidden": "1",
        },
    )
    assert list(response.context["page"]) == [ivana]
    assert list(
        client.get("/", {"tab": "applied", "audience": ["me", "person-ivana"]}).context[
            "page"
        ]
    ) == [personal]
    assert (
        b'name="audience" type="checkbox" value="person-ivana" checked'
        in response.content
    )
    assert b'name="show_hidden" type="checkbox" value="1" checked' in response.content


def test_people_rules_reclassify_existing_jobs_through_admin(admin_client, source):
    job = make_job(source, "Python Illustrator")
    response = admin_client.post(
        reverse("admin:sources_person_add"),
        {
            "name": "Ana",
            "slug": "ana",
            "pattern": "Python",
            "enabled": "on",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    person = Person.objects.get(slug="ana")
    assert job.relevant_people.get() == person
    assert list(admin_client.get("/", {"audience": "person-ana"}).context["page"]) == [
        job
    ]

    response = admin_client.post(
        reverse("admin:sources_person_change", args=[person.pk]),
        {"name": "Ana", "pattern": "[", "enabled": "on", "_save": "Save"},
    )
    assert response.status_code == 200
    assert "pattern" in response.context["adminform"].form.errors
    person.refresh_from_db()
    assert person.pattern == "Python"

    response = admin_client.post(
        reverse("admin:sources_person_change", args=[person.pk]),
        {"name": "Ana", "pattern": "Illustrator", "_save": "Save"},
    )
    assert response.status_code == 302
    assert not job.relevant_people.exists()
    assert b'id="audience-person-ana"' not in admin_client.get("/").content


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Python Intern", False),
        ("Python INTERNSHIP", False),
        ("Python (internships)", False),
        ("Python Internet Engineer", True),
        ("Python International Engineer", True),
    ],
)
def test_personal_recommendation_excludes_whole_words(title, expected):
    assert MatchingRules(personal="Python").recommends(title) is expected


def test_editing_personal_exclusions_updates_existing_recommendations(
    admin_client, source
):
    MatchingRules.objects.create(pk=1, personal="Python")
    job = make_job(source, "Python Trainee", relevant=True)
    other = Person.objects.create(name="Another person", slug="another")
    job.relevant_people.add(other)
    response = admin_client.post(
        reverse("admin:sources_matchingrules_change", args=[1]),
        {"personal": "Python", "personal_exclusions": "trainee", "_save": "Save"},
    )
    assert response.status_code == 302
    job.refresh_from_db()
    assert not job.relevant
    assert job.relevant_people.get() == other


def test_unrecommended_filter_excludes_matches_for_any_enabled_person(client, source):
    person = Person.objects.create(name="Ana", slug="ana")
    recommended_for_me = make_job(source, "Personal", relevant=True)
    recommended_for_ana = make_job(source, "Ana")
    recommended_for_ana.relevant_people.add(person)
    other = make_job(source, "Other")

    response = client.get("/", {"audience": "unrecommended"})
    assert list(response.context["page"]) == [other]
    response = client.get("/", {"audience": ["me", "unrecommended"]})
    assert set(response.context["page"]) == {recommended_for_me, other}


def test_source_status_filter_includes_selected_statuses(client, source):
    source.status = "ok"
    source.save()
    failed = Source.objects.create(
        company=Company.objects.create(
            name="Failed", website="https://failed.example/"
        ),
        status="error",
    )
    disabled = Source.objects.create(
        company=Company.objects.create(
            name="Disabled", website="https://disabled.example/"
        ),
        status="error",
        enabled=False,
    )

    response = client.get("/sources/", {"status": ["status:error", "disabled"]})
    assert set(response.context["sources"]) == {failed, disabled}
    response = client.get("/sources/", {"status": "status:error"})
    assert list(response.context["sources"]) == [failed]


def test_unwanted_jobs_are_only_in_the_unwanted_tab(admin_client, source):
    MatchingRules.objects.create(pk=1, personal="Python")
    flagged = make_job(source, "Python Developer - Example Casino", relevant=True)
    source.company.name = "ExampleBet"
    source.company.save(update_fields=["name"])
    company_match = make_job(source, "Analyst")
    other = Company.objects.create(name="Other", website="https://other.example/")
    other_source = Source.objects.create(company=other, career_url=other.website)
    regular = make_job(other_source, "ExampleCasino Assistant")

    url = reverse("admin:sources_matchingrules_change", args=[1])
    response = admin_client.post(
        url,
        {
            "personal": "Python",
            "unwanted_terms": "example casino\nexamplebet",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    assert list(
        admin_client.get("/", {"audience": "unrecommended"}).context["page"]
    ) == [regular]
    assert not list(admin_client.get("/", {"audience": "me"}).context["page"])
    response = admin_client.get("/", {"tab": "unwanted"})
    assert set(response.context["page"]) == {flagged, company_match}
    assert b"job-badge-personal" not in response.content
    assert admin_client.get("/api/jobs/").json()["count"] == 1

    assert (
        admin_client.post(
            url, {"personal": "Python", "unwanted_terms": "", "_save": "Save"}
        ).status_code
        == 302
    )
    assert list(admin_client.get("/", {"audience": "me"}).context["page"]) == [flagged]


def test_job_attributes_from_listing_and_structured_detail(client, source):
    from bs4 import BeautifulSoup

    from apps.scraping.browser import job_details, selected_jobs

    url = "https://example.com/jobs/engineer"
    html = BeautifulSoup(
        f'<article><a href="{url}">Engineer</a><p class="shift">Second shift</p></article>',
        "html.parser",
    )
    listing = selected_jobs(
        source.career_url,
        html,
        {"listing": {"items": "article", "title": "a", "link": "a", "shift": ".shift"}},
    )[url]
    page = Mock(url=url)
    page.content.return_value = """
      <script type="application/ld+json">
      {"@type":"JobPosting", "title":"Engineer", "employmentType":["FULL_TIME", "CONTRACTOR"],
      "jobLocationType":"TELECOMMUTE",
      "jobLocation":{"address":{"addressLocality":"Subotica","addressCountry":"RS"}},
      "description":"<p>Flexible working hours</p>"}
      </script>
    """
    detail = job_details(page, listing, {}, metadata_only=True)
    assert detail.pop("metadata_checked") is True
    listing.pop("url")
    listing.pop("title")
    make_job(source, "Engineer", **listing, **detail)
    response = client.get("/")
    for value in (
        "Subotica, RS",
        "Second shift",
        "Full-time",
        "Contract",
        "Remote",
        "Flexible working hours",
    ):
        assert value.encode() in response.content
