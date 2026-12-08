import re


def matches(title: str, pattern: str) -> bool:
    return bool(pattern and re.search(pattern, title, re.I))
