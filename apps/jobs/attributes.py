import re

JOB_ATTRIBUTES = ("location", "shift", "employment_type", "work_mode", "flexible_hours")


def clean_value(value):
    return " ".join(value.split())[:240] if isinstance(value, str) else ""


def combine(values):
    return " · ".join(dict.fromkeys(filter(None, values)))


def address_text(value):
    if isinstance(value, str):
        return clean_value(value)
    if not isinstance(value, dict):
        return ""
    address = value.get("address", value)
    if isinstance(address, str):
        return clean_value(address)
    if not isinstance(address, dict):
        return ""
    country = address.get("addressCountry")
    if isinstance(country, dict):
        country = country.get("name")
    parts = (address.get("addressLocality"), address.get("addressRegion"), country)
    return ", ".join(
        dict.fromkeys(filter(None, map(clean_value, parts)))
    ) or clean_value(value.get("name"))


def as_list(value):
    return value if isinstance(value, list) else [value]


EMPLOYMENT_LABELS = {
    "fulltime": "Full-time",
    "parttime": "Part-time",
    "contractor": "Contract",
    "contract": "Contract",
    "temporary": "Temporary",
    "intern": "Internship",
    "internship": "Internship",
    "perdiem": "Per diem",
    "volunteer": "Volunteer",
}
WORK_MODE_LABELS = {
    "telecommute": "Remote",
    "remote": "Remote",
    "fullyremote": "Remote",
    "onsite": "On-site",
    "hybrid": "Hybrid",
}


def normalize_attribute(field, value):
    value = clean_value(value)
    key = re.sub(r"[\s_-]+", "", value.casefold())
    if field == "employment_type":
        return EMPLOYMENT_LABELS.get(key, value)
    if field == "work_mode":
        return WORK_MODE_LABELS.get(key, value)
    return value


def structured_attributes(posting):
    hours = clean_value(posting.get("workHours"))
    location = combine(
        address_text(place) for place in as_list(posting.get("jobLocation"))
    )
    values = {
        "location": location,
        "employment_type": combine(
            normalize_attribute("employment_type", value)
            for value in as_list(posting.get("employmentType"))
        ),
        "work_mode": combine(
            normalize_attribute("work_mode", value)
            for value in as_list(posting.get("jobLocationType"))
        ),
    }
    if re.search(r"\b(?:shifts?|smen\w*)\b", hours, re.I):
        values["shift"] = hours
    if re.search(r"\b(?:flexib\w*|klizn\w*|fleksibiln\w*)\b", hours, re.I):
        values["flexible_hours"] = hours
    return {field: value for field, value in values.items() if value}


def selected_attributes(node, settings):
    values = {}
    for field in JOB_ATTRIBUTES:
        if selector := settings.get(field):
            match = node.select_one(selector)
            if match and (
                value := normalize_attribute(field, match.get_text(" ", strip=True))
            ):
                values[field] = value
    return values


def explicit_schedule(text):
    if not text:
        return {}
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if match := re.match(r"^(?:shift|smena|smene)\s*:\s*(.+)$", line, re.I):
            values.setdefault("shift", clean_value(match[1]))
        if match := re.match(
            r"^(?:flexible working hours|flexible hours|klizno radno vreme|fleksibilno radno vreme)\b(?:$|[\s:(.,;])",
            line,
            re.I,
        ):
            if not re.search(r"\b(?:no|not|ne|nema|unavailable)\b", line, re.I):
                values.setdefault("flexible_hours", clean_value(line))
    return values
