import re
from collections.abc import Callable
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

TAGS = frozenset(
    [
        "p",
        "div",
        "br",
        "h1",
        "h2",
        "h3",
        "h4",
        "b",
        "strong",
        "i",
        "em",
        "u",
        "s",
        "ul",
        "ol",
        "li",
        "blockquote",
        "a",
        "img",
        "hr",
        "table",
        "tbody",
        "thead",
        "tr",
        "td",
        "th",
        "span",
    ]
)
VOID = frozenset({"br", "hr", "img"})
SKIP = frozenset({"script", "style", "iframe", "object", "svg", "template", "head"})
PLACEHOLDER = re.compile(r"\{(name|email)\}", re.IGNORECASE)


def personalize(value: str, fields: dict[str, str]) -> str:
    return PLACEHOLDER.sub(lambda m: fields.get(m[1].lower(), m[0]), value)


def web_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and not any(c.isspace() or ord(c) < 32 for c in value)
        )
    except ValueError:
        return False


class EmailHTML(HTMLParser):
    def __init__(self, fields: dict[str, str], track: Callable[[str], str]):
        super().__init__()
        self.fields = fields
        self.track = track
        self.html: list[str] = []
        self.text: list[str] = []
        self.stack: list[str] = []
        self.skipped: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skipped:
            return
        if tag in SKIP:
            self.skipped = tag
        if tag not in TAGS or self.skipped:
            return
        values = dict(attrs)
        allowed = {}
        if tag == "a" and (url := values.get("href")) and web_url(url):
            allowed["href"] = self.track(url)
        if tag == "img":
            url = values.get("src") or ""
            if not web_url(url):
                return
            allowed = {"src": url, "alt": personalize(values.get("alt") or "", self.fields)}
            allowed["style"] = "max-width:100%;height:auto;vertical-align:middle"
        for attr in ("width", "height", "colspan", "rowspan"):
            value = values.get(attr) or ""
            if tag in {"img", "table", "td", "th"} and re.fullmatch(r"[1-9][0-9]{0,3}%?", value):
                allowed[attr] = value
        # Keep presentation styles while excluding URLs, positioning and executable CSS.
        styles = []
        safe_properties = {
            "color",
            "background-color",
            "font-size",
            "font-weight",
            "font-style",
            "text-align",
            "text-decoration",
            "line-height",
            "padding",
            "margin",
            "border",
            "border-collapse",
            "border-radius",
            "vertical-align",
        }
        for declaration in (values.get("style") or "").lower().split(";"):
            key, _, value = declaration.partition(":")
            key, value = key.strip(), value.strip()
            if key in safe_properties and re.fullmatch(r"[a-z0-9#,.% -]{1,80}", value):
                styles.append(f"{key}:{value}")
        if styles:
            allowed["style"] = ";".join(filter(None, [allowed.get("style"), *styles]))
        attrs_out = "".join(
            f' {key}="{escape(value, quote=True)}"' for key, value in allowed.items()
        )
        self.html.append(f"<{tag}{attrs_out}>")
        if tag not in VOID:
            self.stack.append(tag)
        if tag == "br":
            self.text.append("\n")
        if tag == "img" and allowed["alt"]:
            self.text.append(allowed["alt"])

    def handle_endtag(self, tag: str) -> None:
        if tag == self.skipped:
            self.skipped = None
            return
        if self.skipped or tag not in self.stack:
            return
        while self.stack:
            current = self.stack.pop()
            self.html.append(f"</{current}>")
            if current == tag:
                break
        if tag in {"p", "div", "li", "tr", "blockquote", "h1", "h2", "h3", "h4"}:
            self.text.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipped:
            value = personalize(data, self.fields)
            self.html.append(escape(value))
            self.text.append(value)


def clean_html(
    html: str, fields: dict[str, str] | None = None, track: Callable[[str], str] = lambda s: s
) -> tuple[str, str]:
    parser = EmailHTML(fields or {}, track)
    parser.feed(html)
    parser.close()
    return "".join(parser.html) + "".join(f"</{tag}>" for tag in reversed(parser.stack)), "".join(
        parser.text
    )
