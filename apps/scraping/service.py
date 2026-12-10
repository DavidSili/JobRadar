import logging
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

from django.db import transaction
from django.utils import timezone
from playwright.sync_api import Error, sync_playwright
from pydantic import ValidationError
from soupsieve import SelectorSyntaxError

from apps.jobs.attributes import explicit_schedule
from apps.jobs.models import Job
from apps.matching.rules import matches
from apps.scraping.browser import discover, job_details, retry_forbidden, scan
from apps.scraping.contracts import JobData, SourceOptions
from apps.scraping.models import ScanRun, ScrapeBatch
from apps.sources.models import MatchingRules, Person, Source

logger = logging.getLogger("jobradar")
SCRAPE_ERRORS = (
    Error,
    ValueError,
    KeyError,
    TypeError,
    re.error,
    SelectorSyntaxError,
    ValidationError,
)


def check_sources(*, force=False, company=None, trigger=ScrapeBatch.Trigger.MANUAL):
    batch = ScrapeBatch.objects.create(started_at=timezone.now(), trigger=trigger)
    try:
        run_sources(batch, force=force, company=company)
    except Exception as error:
        batch.status = "failed"
        batch.error = str(error)
        raise
    else:
        batch.status = "completed"
    finally:
        batch.finished_at = timezone.now()
        batch.save(update_fields=["status", "error", "finished_at"])


def run_sources(batch, *, force, company):
    sources = Source.objects.filter(enabled=True).order_by("pk")
    if company:
        sources = sources.filter(company__name__iexact=company)
    ids = list(sources.values_list("pk", flat=True))
    if not ids:
        return
    rules = MatchingRules.objects.filter(pk=1).first() or MatchingRules()
    people = list(Person.objects.filter(enabled=True))
    # Keep Playwright's event loop off the thread that uses Django's ORM.
    with ThreadPoolExecutor(max_workers=1) as browser_thread:

        def run_browser(operation, *args):
            return browser_thread.submit(operation, *args).result()

        browser_stack = ExitStack()

        def launch():
            playwright = browser_stack.enter_context(sync_playwright())
            return playwright, playwright.chromium.launch()

        try:
            playwright, headless = run_browser(launch)
            headed = None

            def get_headed():
                nonlocal headed
                if headed is None:
                    headed = playwright.chromium.launch(headless=False)
                return headed

            for source_id in ids:
                check_source(
                    source_id,
                    rules,
                    headless,
                    get_headed,
                    force,
                    run_browser,
                    people,
                    batch=batch,
                )
        finally:
            run_browser(browser_stack.close)


@transaction.atomic
def check_source(
    source_id, rules, headless, get_headed, force, run_browser, people=(), *, batch=None
):
    source = (
        Source.objects.select_for_update().select_related("company").get(pk=source_id)
    )
    now = timezone.now()
    if not source.enabled or (
        not force
        and source.checked_at
        and timezone.localdate(source.checked_at) == timezone.localdate(now)
    ):
        if batch is not None:
            ScanRun.objects.create(
                batch=batch, source=source, started_at=now, status="skipped"
            )
        return
    run = ScanRun(batch=batch, source=source, started_at=now, status="error")
    page = visible_page = None
    try:
        config = SourceOptions.model_validate(source.options).model_dump(
            exclude_none=True
        )
        headed = config["headed"]
        page = run_browser(lambda: (get_headed() if headed else headless).new_page())

        def visible_retry(error):
            nonlocal visible_page
            logger.warning(
                "Retry in headed Chromium: %s", error, extra={"source_id": source_id}
            )
            visible_page = get_headed().new_page()
            return visible_page

        def navigate(operation):
            return run_browser(
                retry_forbidden,
                visible_page or page,
                None if headed or visible_page else visible_retry,
                operation,
            )

        source.career_url = (
            config.get("career_url")
            or source.career_url
            or navigate(lambda current: discover(current, source.company.website))
        )
        found, run.status, run.pages = navigate(
            lambda current: scan(current, source.career_url, config)
        )
        complete_listing = run.status in {"ok", "empty"}
        run.jobs_found = len(found)
        existing = {
            row.key: row for row in Job.objects.filter(source=source, key__in=found)
        }
        for key, item in found.items():
            previous = existing.get(key)
            details = config.get("detail")
            stale_title = (
                details
                and previous
                and details.get("retry_title")
                and re.search(details["retry_title"], previous.title, re.I)
            )
            needs_rich_body = (
                details and details.get("body") and previous and not previous.body_html
            )
            title_only = details and details.get("only_missing_title")
            needs_title = item.pop("_needs_title", False)
            if details and (
                needs_title
                if title_only
                else (
                    not previous
                    or not previous.detail_complete
                    or stale_title
                    or needs_rich_body
                )
            ):
                try:
                    item.update(
                        navigate(lambda current: job_details(current, item, details)),
                        detail_complete=True,
                    )
                except SCRAPE_ERRORS as exc:
                    item["detail_complete"] = False
                    run.detail_errors.append(
                        {"url": item["url"], "error": str(exc).splitlines()[0]}
                    )
            elif details and not title_only and previous and previous.detail_complete:
                item["title"] = previous.title
                if details and details.get("body") and previous.body_html:
                    item.pop("body", None)
                    item.pop("body_html", None)
            if (
                config["fetch_job_metadata"]
                and not (config.get("listing") or {}).get("inline")
                and not item.get("metadata_checked")
                and (force or previous is None or not previous.metadata_checked)
            ):
                try:
                    item.update(
                        navigate(
                            lambda current: job_details(
                                current, item, details or {}, metadata_only=True
                            )
                        )
                    )
                except SCRAPE_ERRORS as exc:
                    logger.info(
                        "Job metadata unavailable: %s",
                        str(exc).splitlines()[0],
                        extra={"source_id": source_id},
                    )
            description = item.get("body") or (previous.body if previous else "")
            for field, value in explicit_schedule(description).items():
                if previous is None or not getattr(previous, field):
                    item.setdefault(field, value)
            if not item["title"]:
                continue
            data = JobData.model_validate(item).model_dump(exclude_none=True)
            data["url"] = item["url"]
            title = data["title"]
            data.update(
                is_active=True,
                relevant=rules.recommends(title),
                unwanted=rules.marks_unwanted(title, source.company.name),
            )
            if previous:
                for field, value in data.items():
                    setattr(previous, field, value)
                previous.save(update_fields=list(data))
            else:
                previous = Job.objects.create(
                    source=source, key=key, first_seen=now, **data
                )
                run.new_jobs += 1
            previous.relevant_people.set(
                person.pk for person in people if matches(title, person.pattern)
            )
        if complete_listing:
            Job.objects.filter(source=source, is_active=True).exclude(
                key__in=found
            ).update(is_active=False)
        if run.detail_errors and run.status == "ok":
            run.status = "detail_error"
        if run.status == "no_jobs_detected":
            run.error = "No listings matched and no explicit empty state was found"
        if run.status == "page_limit":
            run.error = "Pagination reached max_pages"
    except SCRAPE_ERRORS as exc:
        run.status = "error"
        run.error = str(exc).splitlines()[0]
    finally:
        if page is not None:
            run_browser(page.close)
        if visible_page is not None:
            run_browser(visible_page.close)
    source.checked_at = now
    source.status = run.status
    source.error = run.error
    if run.status in {"ok", "empty"}:
        source.last_success_at = now
    source.save(
        update_fields=["career_url", "checked_at", "status", "error", "last_success_at"]
    )
    run.save()
    logger.info(
        "Source checked",
        extra={
            "source_id": source_id,
            "status": run.status,
            "jobs": run.jobs_found,
            "pages": run.pages,
        },
    )
