import json
import re
from collections import deque
from time import monotonic
from urllib.parse import (
    parse_qsl,
    quote,
    unquote,
    unquote_plus,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

from bs4 import BeautifulSoup
from playwright.sync_api import Error, TimeoutError

from apps.jobs.attributes import (
    explicit_schedule,
    selected_attributes,
    structured_attributes,
)
from apps.jobs.descriptions import description_fields

CAREER = re.compile(
    r"\b(careers?|jobs|vacancies|open positions|join (us|our team)|work with us|"
    r"karijer[aeu]|zaposlenje|poslovi|otvorene pozicije|pridru[žz]i (nam )?se|"
    r"каријера|запослење|послови)\b",
    re.I,
)
JOB_PATH = r"/(?:jobs?|job-openings|open-positions|vacancies|positions)/[^/]+"
INTEREST = r"\b(php|python|symfony|backend|back.end|full.stack|developer|automation|automati\w*|scraping|crawling|data (engineer|extraction)|ai|llm|n8n|software engineer|business systems|application support|poslovn\w* sistem\w*|sistemski administrator|devops|erp|sap|business intelligence|tehnolo\w* inovacij\w*|poslovn\w* analiz\w*|data analy\w*|cybersecurity|informacion\w* bezbednost|qa|it)\b"


def web_url(base, value):
    parts = urlsplit(urljoin(base, value))
    if parts.scheme in {"http", "https"} and parts.hostname and not parts.username:
        return urlunsplit(parts._replace(fragment=""))
    return None


def job_url(url):
    parts = urlsplit(url)
    if parts.hostname not in {
        "jobs.smartrecruiters.com",
        "careers.smartrecruiters.com",
    }:
        return url
    query = "&".join(
        field
        for field in parts.query.split("&")
        if unquote_plus(field.partition("=")[0]).lower() != "trid"
    )
    return urlunsplit(parts._replace(query=query))


def words(value):
    return re.sub(r"[-_/]+", " ", value)


class NavigationError(ValueError):
    def __init__(self, response, url):
        self.status = response.status if response else None
        super().__init__(f"HTTP {self.status or '?'}: {url}")


def retry_forbidden(page, headed_page, operation):
    try:
        return operation(page)
    except NavigationError as exc:
        if exc.status != 403 or headed_page is None:
            raise
        return operation(headed_page(exc))


def load(page, url, selector=None):
    response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
    if response is None or not response.ok:
        raise NavigationError(response, url)
    if selector:
        page.locator(selector).first.wait_for(state="attached", timeout=6000)
    else:
        # Give client-rendered navigation and listings a short window to appear.
        page.wait_for_timeout(1200)
    return page.url, BeautifulSoup(page.content(), "html.parser")


def career_candidates(home, html):
    ranked = {}
    for node in html.select("a[href], iframe[src]"):
        url = web_url(home, node.get("href") or node.get("src"))
        if not url or url == web_url(home, home):
            continue
        path = urlsplit(url).path.strip("/")
        label = node.get_text(" ", strip=True)
        if not CAREER.search(words(path)) and not CAREER.fullmatch(words(label)):
            continue
        score = 2 * bool(CAREER.fullmatch(words(label))) + bool(
            CAREER.fullmatch(words(path.rsplit("/", 1)[-1]))
        )
        ranked[url] = max(score, ranked.get(url, 0))
    return sorted(ranked, key=ranked.get, reverse=True)


def discover(page, website):
    home, html = load(page, website)
    candidates = career_candidates(home, html)[:6]
    candidates += [
        urljoin(home, "/" + path) for path in ("karijera", "careers", "career", "jobs")
    ]
    forbidden = None
    for url in dict.fromkeys(candidates):
        try:
            resolved, html = load(page, url)
        except NavigationError as exc:
            if exc.status == 403:
                forbidden = exc
            continue
        except (Error, ValueError):
            continue
        headings = " ".join(
            node.get_text(" ", strip=True) for node in html.select("title, h1, h2")
        )
        if web_url(resolved, resolved) != web_url(home, home) and (
            CAREER.search(headings)
            or (url in candidates[:6] and job_links(resolved, html, JOB_PATH))
        ):
            return resolved
    if forbidden is not None:
        raise forbidden
    raise ValueError("Karijerna stranica nije potvrđena")


def postings(value):
    if isinstance(value, dict):
        kinds = value.get("@type", [])
        if isinstance(kinds, str):
            kinds = [kinds]
        if isinstance(kinds, list) and any(
            str(kind).rsplit("/", 1)[-1] == "JobPosting" for kind in kinds
        ):
            yield value
        for child in value.values():
            yield from postings(child)
    elif isinstance(value, list):
        for child in value:
            yield from postings(child)


def structured_postings(html):
    for script in html.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.get_text())
        except ValueError:
            continue
        yield from postings(data)


def job_links(base, html, pattern):
    jobs = {}
    for node in html.select("a[href]"):
        url = web_url(base, node["href"])
        if not url or not re.fullmatch(pattern, urlsplit(url).path.rstrip("/"), re.I):
            continue
        heading = node.select_one("h2, h3, h4, h5")
        title = (heading or node).get_text(" ", strip=True)
        title = re.sub(r"\s+Learn more$", "", title, flags=re.I)
        if title.casefold() in {"link", "linku", "prijavi se"}:
            continue
        if re.fullmatch(r"learn more|apply(?: now)?|read more", title, re.I):
            previous = node.find_previous(["h3", "h4"])
            title = previous.get_text(" ", strip=True) if previous else ""
        url = job_url(url)
        if title and not title.casefold().startswith(
            ("opšta prijava", "general application")
        ):
            jobs.setdefault(url, {"url": url, "title": title})
    for item in structured_postings(html):
        target = item.get("url")
        url = web_url(base, target if isinstance(target, str) and target else base)
        if url and isinstance(item.get("title"), str):
            url = job_url(url)
            job = {"url": url, "title": item["title"], **structured_attributes(item)}
            if isinstance(description := item.get("description"), str):
                job.update(description_fields(description, url))
            jobs[url] = job
    return jobs


def actions(page, steps):
    for step in steps:
        target = page.locator(step["selector"]).first
        action = step["action"]
        timeout = step.get("timeout_ms", 6000)
        try:
            if action == "click":
                target.click(timeout=timeout)
            elif action == "wait":
                target.wait_for(state=step.get("state", "visible"), timeout=timeout)
            elif action == "fill":
                target.fill(step["value"], timeout=timeout)
            elif action == "select":
                target.select_option(value=step["value"], timeout=timeout)
            else:
                raise ValueError(f"Unknown action: {action}")
        except TimeoutError:
            if not step.get("optional"):
                raise


def title_from_job_url(url):
    segments = urlsplit(url).path.rstrip("/").split("/")
    slug = segments[-1]
    if slug == "job" and len(segments) > 2:
        slug = segments[-2]
    slug = re.sub(r"^\d+(?:[-_]+|$)", "", unquote(slug))
    text = re.sub(r"[-_\s]+", " ", slug).strip()
    return text[:1].upper() + text[1:] if re.search(r"[^\W\d_]", text) else ""


def selected_jobs(base, html, company):
    listing = company.get("listing")
    if not listing:
        return job_links(base, html, company.get("job_path", JOB_PATH))
    jobs = {}
    excluded_title = (
        re.compile(listing["exclude_title"], re.I)
        if listing.get("exclude_title")
        else None
    )
    for card in html.select(listing["items"]):
        title = card.select_one(listing["title"]) if listing.get("title") else card
        text = title.get_text(" ", strip=True) if title else ""
        detail_title_only = (company.get("detail") or {}).get("only_missing_title")
        needs_title = detail_title_only and (
            not text
            or re.fullmatch(r"view job|careers page|apply(?: now)?", text, re.I)
        )
        if (not text and not needs_title) or (
            excluded_title and excluded_title.search(text)
        ):
            continue
        if listing.get("inline"):
            key = f"{web_url(base, base)}#posting={quote(card.get('id') or text, safe='')}"
            job = {"id": key, "url": web_url(base, base), "title": text}
        else:
            link = card.select_one(listing["link"]) if listing.get("link") else card
            url = web_url(base, link["href"]) if link and link.get("href") else None
            if not url or url == web_url(base, base):
                continue
            key = job_url(url)
            job = {"url": key, "title": text}
            if needs_title:
                job["title"] = title_from_job_url(url)
                job["_needs_title"] = True
        if (selector := listing.get("body")) and (node := card.select_one(selector)):
            job.update(description_fields(node.decode_contents(), base))
        job.update(selected_attributes(card, listing))
        jobs[key] = job
    return jobs


def scan(page, career, company):
    pending = deque([company.get("jobs_url") or career])
    queued = set(pending)
    jobs = {}
    pager = company.get("pagination", {})
    limit = pager.get("max_pages", 10)
    if not isinstance(limit, int) or limit < 1:
        raise ValueError("pagination.max_pages must be a positive integer")
    mode = pager.get("type", "links")
    if mode not in {"links", "click", "load_more", "query"}:
        raise ValueError(f"Unknown pagination type: {mode}")
    pages = 0
    empty = False
    clicked = False
    visited_results = set()
    while (pending or clicked) and pages < limit:
        if not clicked:
            start_url = pending.popleft()
            base, html = load(page, start_url)
            if pages == 0:
                actions(page, company.get("steps", []))
            if selector := company.get("wait_for"):
                if empty_selector := company.get("empty_selector"):
                    selector = f":is({selector}, {empty_selector})"
                page.locator(selector).first.wait_for(state="attached", timeout=6000)
            base, html = page.url, BeautifulSoup(page.content(), "html.parser")
            queued.add(base)
        current = selected_jobs(base, html, company)
        empty_selector = company.get("empty_selector")
        empty = bool(empty_selector and page.locator(empty_selector).first.is_visible())
        signature = frozenset(current)
        if signature and signature in visited_results and mode != "links":
            raise ValueError("Pagination repeated a result page")
        visited_results.add(signature)
        jobs.update(current)
        pages += 1
        if mode == "query":
            control = page.locator(pager["selector"]).first
            if (
                control.is_visible()
                and control.is_enabled()
                and control.get_attribute("aria-disabled") != "true"
            ):
                parts = urlsplit(base)
                query = dict(parse_qsl(parts.query, keep_blank_values=True))
                parameter = pager["parameter"]
                query[parameter] = str(int(query.get(parameter, 1)) + 1)
                pending.append(
                    urlunsplit(
                        parts._replace(
                            query=urlencode(query, quote_via=quote, safe=",")
                        )
                    )
                )
            continue

        if mode in {"click", "load_more"}:
            control = page.locator(pager["selector"]).first
            clicked = (
                control.is_visible()
                and control.is_enabled()
                and control.get_attribute("aria-disabled") != "true"
            )
            if clicked and pages < limit:
                control.click(timeout=6000)
                deadline = monotonic() + pager.get("timeout_ms", 6000) / 1000
                while True:
                    base, html = page.url, BeautifulSoup(page.content(), "html.parser")
                    updated = selected_jobs(base, html, company)
                    if (
                        updated
                        and frozenset(updated) != signature
                        and (mode != "load_more" or set(updated) - signature)
                    ):
                        break
                    if monotonic() >= deadline:
                        raise ValueError(
                            "Pagination click did not produce new listings"
                        )
                    page.wait_for_timeout(150)
            continue

        pattern = (
            pager.get("pattern")
            or company.get("pagination_url")
            or company.get("pagination_path")
        )
        selector = pager.get("selector")
        if pattern or selector:
            for node in html.select(selector or "a[href]"):
                if not node.get("href"):
                    continue
                link = web_url(base, node["href"])
                if (
                    not link
                    or link in queued
                    or urlsplit(link).netloc != urlsplit(base).netloc
                ):
                    continue
                parts = urlsplit(link)
                use_query = pager.get("include_query") or company.get("pagination_url")
                target = f"{parts.path}?{parts.query}" if use_query else parts.path
                if not pattern or re.fullmatch(pattern, target):
                    pending.append(link)
                    queued.add(link)
    status = (
        "page_limit"
        if pending or clicked
        else "ok"
        if jobs
        else "empty"
        if empty
        else "no_jobs_detected"
    )
    return jobs, status, pages


def job_details(page, job, settings, *, metadata_only=False):
    response = page.goto(job["url"], wait_until="domcontentloaded", timeout=15000)
    if response is None or not response.ok:
        raise NavigationError(response, job["url"])
    actions(page, settings.get("steps", []))
    values = {}
    for field in () if metadata_only else ("title", "body"):
        selector = settings.get(field)
        if selector:
            node = page.locator(selector).first
            if field == "body":
                description = description_fields(
                    node.inner_html(timeout=5000), page.url
                )
                if not description:
                    raise ValueError(f"Empty detail field {field}: {selector}")
                values.update(description)
            else:
                value = node.inner_text(timeout=5000).strip()
                if not value:
                    raise ValueError(f"Empty detail field {field}: {selector}")
                values[field] = value
    html = BeautifulSoup(page.content(), "html.parser")
    entries = list(structured_postings(html))
    if len(entries) == 1:
        posting = entries[0]
        if isinstance(description := posting.get("description"), str):
            text = BeautifulSoup(description, "html.parser").get_text("\n", strip=True)
            values.update(explicit_schedule(text))
        values.update(structured_attributes(posting))
    values.update(selected_attributes(html, settings))
    values["metadata_checked"] = True
    return values
