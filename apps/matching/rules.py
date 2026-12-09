import re


def matches(title: str, pattern: str) -> bool:
    return bool(pattern and re.search(pattern, title, re.I))


def contains_excluded_term(title: str, terms: str) -> bool:
    return any(
        re.search(rf"(?<!\w){re.escape(term)}(?!\w)", title, re.I)
        for line in terms.splitlines()
        if (term := line.strip())
    )
