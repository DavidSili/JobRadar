import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.companies.models import Company
from apps.jobs.models import Job
from apps.matching.rules import matches
from apps.scraping.browser import job_url
from apps.scraping.models import ScanRun, ScrapeBatch
from apps.sources.models import MatchingRules, Person, Source


def read(path, default):
    return (
        json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default
    )


def timestamp(value):
    if not value:
        return None
    parsed = parse_datetime(value)
    if parsed and timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return parsed


class Command(BaseCommand):
    help = (
        "Import Local_scraping companies, scraper rules, seen jobs and careers reports."
    )

    def add_arguments(self, parser):
        parser.add_argument("directory", type=Path)
        parser.add_argument("--include-discovered", action="store_true")

    @transaction.atomic
    def handle(self, *args, directory, include_discovered, **options):
        config_path = directory / "companies.json"
        if not config_path.is_file():
            raise CommandError(f"Missing configuration: {config_path}")
        config = read(config_path, {})
        companies = config if isinstance(config, list) else config["sites"]
        settings = {} if isinstance(config, list) else config.get("settings", {})
        rules, first_import = MatchingRules.objects.get_or_create(
            pk=1,
            defaults={
                "personal": settings.get("match", ""),
            },
        )
        ivana = Person.objects.filter(slug="ivana").first()
        if first_import and ivana is None and settings.get("match_ivana"):
            ivana = Person.objects.create(
                name="Ivana", slug="ivana", pattern=settings["match_ivana"]
            )
        archive = directory / "data" / "careers"
        entries = read(archive / "registry.json", {})
        by_website = {}
        by_name = {}
        for item in companies:
            self.import_source(item, entries, by_website, by_name)
        if include_discovered:
            for item in read(archive / "companies-discovered.json", []):
                if item["website"] not in by_website:
                    self.import_source(
                        {**item, "enabled": False}, entries, by_website, by_name
                    )
        # Archive sources that were monitored before their removal as inactive sources.
        for website, entry in entries.items():
            if website not in by_website:
                self.import_source(
                    {
                        "website": website,
                        "name": entry.get("name", website),
                        "enabled": False,
                    },
                    entries,
                    by_website,
                    by_name,
                )

        job_count = run_count = 0
        for file in sorted(archive.glob("careers_*.json")):
            report = read(file, {})
            when = timestamp(report.get("checked_at"))
            if not when:
                continue
            summaries = report.get("companies", [])
            if summaries:
                batch, _ = ScrapeBatch.objects.get_or_create(
                    historical_date=timezone.localdate(when),
                    defaults={
                        "started_at": when,
                        "trigger": "historical",
                        "status": "historical",
                    },
                )
                if when < batch.started_at:
                    batch.started_at = when
                    batch.save(update_fields=["started_at"])
            for summary in summaries:
                source = by_website.get(summary.get("website")) or by_name.get(
                    summary["name"]
                )
                if source:
                    _, created = ScanRun.objects.get_or_create(
                        source=source,
                        started_at=when,
                        defaults={
                            "batch": batch,
                            "status": summary.get("status", "unknown"),
                            "error": summary.get("error") or "",
                            "pages": summary.get("pages") or 0,
                            "jobs_found": summary.get("jobs_found"),
                            "new_jobs": summary.get("new_jobs_count") or 0,
                            "detail_errors": summary.get("detail_errors") or [],
                        },
                    )
                    run_count += created
            for item in report.get("new_jobs", []):
                source = by_name.get(item["company"])
                if source:
                    job_count += self.import_job(
                        source, item, when, rules, first_import
                    )

        for website, entry in entries.items():
            source = by_website[website]
            for key, item in entry.get("seen_jobs", {}).items():
                fallback = timestamp(
                    entry.get("last_success_at") or entry.get("last_attempt_at")
                )
                job_count += self.import_job(
                    source,
                    {"id": key, **item},
                    fallback or timezone.now(),
                    rules,
                    first_import,
                )
        self.stdout.write(
            self.style.SUCCESS(
                f"Sources: {len(by_website)}, new jobs: {job_count}, new scan records: {run_count}"
            )
        )

    def import_source(self, item, entries, by_website, by_name):
        website = item["website"]
        entry = entries.get(website, {})
        company, _ = Company.objects.get_or_create(
            website=website,
            defaults={
                "name": item["name"],
                "sector": item.get("sector", ""),
                "location": item.get("location", ""),
            },
        )
        source, _ = Source.objects.get_or_create(
            company=company,
            defaults={
                "options": item,
                "career_url": item.get("career_url") or entry.get("career_url") or "",
                "enabled": item.get("enabled", True),
                "status": entry.get("status", "pending"),
                "error": entry.get("error") or "",
                "checked_at": timestamp(entry.get("last_attempt_at")),
                "last_success_at": timestamp(entry.get("last_success_at")),
            },
        )
        by_website[website] = source
        by_name[item["name"]] = source
        if entry.get("name"):
            by_name[entry["name"]] = source

    def import_job(self, source, item, when, rules, first_import):
        if not item.get("url") or not item.get("title"):
            return 0
        url = job_url(item["url"])
        key = job_url(item.get("id") or url)
        title = item["title"]
        job, created = Job.objects.get_or_create(
            source=source,
            key=key,
            defaults={
                "url": url,
                "title": title,
                "first_seen": when,
                "body": item.get("body") or "",
                "location": item.get("location") or "",
                "detail_complete": bool(item.get("detail_complete")),
                "relevant": rules.recommends(title, legacy_match=item.get("relevant")),
                "unwanted": rules.marks_unwanted(title, source.company.name),
            },
        )
        if created:
            if first_import and item.get("relevant_ivana"):
                Person.objects.get_or_create(slug="ivana", defaults={"name": "Ivana"})
            people = Person.objects.filter(enabled=True)
            job.relevant_people.set(
                person.pk
                for person in people
                if (
                    item.get("relevant_ivana", matches(title, person.pattern))
                    if person.slug == "ivana"
                    else matches(title, person.pattern)
                )
            )
        else:
            fields = []
            for field in ("body", "location", "detail_complete"):
                if not getattr(job, field) and item.get(field):
                    setattr(job, field, item[field])
                    fields.append(field)
            if fields:
                job.save(update_fields=fields)
        return int(created)
