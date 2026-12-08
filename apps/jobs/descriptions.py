import nh3
from bs4 import BeautifulSoup

TAGS = {
    "a",
    "abbr",
    "b",
    "blockquote",
    "br",
    "caption",
    "code",
    "dd",
    "div",
    "dl",
    "dt",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "i",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "small",
    "strong",
    "sub",
    "sup",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "u",
    "ul",
}
ATTRIBUTES = {
    "a": {"href", "title"},
    "abbr": {"title"},
    "ol": {"start"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan", "scope"},
}
STRIP_CONTENT = {
    "embed",
    "form",
    "iframe",
    "math",
    "noscript",
    "object",
    "script",
    "style",
    "svg",
    "template",
}


def clean_description(html: str, base_url: str | None = None) -> str:
    return nh3.clean(
        html,
        tags=TAGS,
        attributes=ATTRIBUTES,
        clean_content_tags=STRIP_CONTENT,
        url_schemes={"http", "https", "mailto", "tel"},
        url_relative=("rewrite_with_base", base_url) if base_url else "deny",
    ).strip()


def description_fields(html: str, base_url: str) -> dict[str, str]:
    cleaned = clean_description(html, base_url)
    text = BeautifulSoup(cleaned, "html.parser").get_text("\n", strip=True)
    return {"body": text, "body_html": cleaned} if text else {}
