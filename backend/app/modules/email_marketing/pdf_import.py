import asyncio
import re
from html import escape
from xml.etree import ElementTree

from app.core.errors import ValidationFailed
from app.modules.email_marketing.html_content import clean_html

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_HTML_LENGTH = 200_000


def inline_text(node: ElementTree.Element) -> str:
    parts = [escape(node.text or "")]
    for child in node:
        content = inline_text(child)
        if child.tag in {"b", "i", "u"}:
            content = f"<{child.tag}>{content}</{child.tag}>"
        elif child.tag == "a":
            href = escape(child.get("href", ""), quote=True)
            content = f'<a href="{href}" style="color:inherit">{content}</a>'
        parts.extend((content, escape(child.tail or "")))
    return "".join(parts)


def styled_run(node: ElementTree.Element, font: ElementTree.Element | None) -> str:
    text = inline_text(node)
    if font is None:
        return text
    styles = []
    size = font.get("size", "")
    if size.isdecimal():
        styles.append(f"font-size:{min(96, max(6, int(size)))}px")
    color = font.get("color", "")
    if re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        styles.append(f"color:{color}")
        if all(int(color[i : i + 2], 16) >= 230 for i in (1, 3, 5)):
            styles.append("background-color:#333333")
    family = font.get("family", "").lower()
    if "bold" in family:
        styles.append("font-weight:bold")
    if "italic" in family or "oblique" in family:
        styles.append("font-style:italic")
    return f'<span style="{";".join(styles)}">{text}</span>'


def coordinate(node: ElementTree.Element, name: str) -> int:
    return int(node.get(name) or "0")


def page_html(page: ElementTree.Element, fonts: dict[str, ElementTree.Element]) -> str:
    runs = sorted(
        (node for node in page.findall("text") if "".join(node.itertext()).strip()),
        key=lambda node: (coordinate(node, "top"), coordinate(node, "left")),
    )
    lines: list[list[ElementTree.Element]] = []
    for run in runs:
        if lines and coordinate(run, "top") - coordinate(lines[-1][0], "top") <= 2:
            lines[-1].append(run)
        else:
            lines.append([run])

    result = []
    bottom = 0
    for line in lines:
        line.sort(key=lambda node: coordinate(node, "left"))
        top = min(coordinate(node, "top") for node in line)
        left = coordinate(line[0], "left")
        right = max(coordinate(node, "left") + coordinate(node, "width") for node in line)
        width = coordinate(page, "width")
        aligned = width and abs(left - (width - right)) < width * 0.06
        spacing = min(24, max(0, top - bottom)) if bottom else 0
        bottom = max(coordinate(node, "top") + coordinate(node, "height") for node in line)
        style = f"margin:{spacing}px 0 0;text-align:{'center' if aligned else 'left'}"
        content = " ".join(styled_run(node, fonts.get(node.get("font", ""))) for node in line)
        result.append(f'<p style="{style}">{content}</p>')
    return "".join(result)


async def extract_html(payload: bytes) -> str:
    if not payload.startswith(b"%PDF-") or len(payload) > MAX_PDF_BYTES:
        raise ValidationFailed("Choose a PDF of up to 10 MB.")
    proc = await asyncio.create_subprocess_exec(
        "/usr/bin/pdftohtml",
        "-xml",
        "-i",
        "-stdout",
        "-zoom",
        "1.333333",
        "-f",
        "1",
        "-l",
        "25",
        "-",
        "ignored",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(proc.communicate(payload), timeout=15)
    except TimeoutError as exc:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise ValidationFailed("PDF conversion took too long.") from exc

    if proc.returncode:
        raise ValidationFailed("Could not open the PDF. Check whether it is password protected.")
    output = output.replace(b'<!DOCTYPE pdf2xml SYSTEM "pdf2xml.dtd">', b"", 1)
    if b"<!" in output or len(output) > 2_000_000:
        raise ValidationFailed("Could not read the PDF styles.")
    try:
        # Poppler emits UTF-8 XML. Declarations and entities were excluded above.
        document = ElementTree.fromstring(output)  # noqa: S314
        fonts: dict[str, ElementTree.Element] = {}
        pages = []
        for page in document.findall("page"):
            fonts.update({font.get("id", ""): font for font in page.findall("fontspec")})
            if content := page_html(page, fonts):
                pages.append(content)
    except (ElementTree.ParseError, ValueError) as exc:
        raise ValidationFailed("Could not read the PDF styles.") from exc
    if not pages:
        raise ValidationFailed("No selectable text found. Scanned PDFs need OCR first.")
    html = clean_html("<hr>".join(pages))[0]
    if len(html) > MAX_HTML_LENGTH:
        raise ValidationFailed("The PDF contains too much text for one template block.")
    return html
