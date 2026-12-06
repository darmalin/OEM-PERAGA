from html import escape

from app.modules.email_marketing.html_content import clean_html, personalize
from app.modules.email_marketing.schemas import ArtworkCell, TemplateBlock


class Tracking:
    """Open pixel and click links of one recipient. Every link the email shows is numbered in
    render order, so the click endpoint finds its target by number and redirects only to a link
    the campaign holds. With no base URL the links stay as written (preview, link lookup)."""

    def __init__(self, base: str | None = None) -> None:
        self.base = base.rstrip("/") if base else None
        self.links: list[str] = []

    def href(self, url: str) -> str:
        self.links.append(url)
        return f"{self.base}/click/{len(self.links) - 1}" if self.base else url

    def pixel(self) -> str:
        if not self.base:
            return ""
        return (
            f'<img src="{escape(self.base, quote=True)}/open.gif" width="1" height="1" alt="" '
            'style="display:block;width:1px;height:1px;border:0">'
        )


def tracked_links(blocks: list[TemplateBlock]) -> list[str]:
    """The links of a campaign by number, as the click endpoint resolves them."""
    tracking = Tracking()
    render(blocks, "", tracking)
    return tracking.links


def render_artwork(cells: list[ArtworkCell], hrefs: list[str | None]) -> str:
    width = sum(cell.width for cell in cells)
    columns = []
    for cell, target in zip(cells, hrefs, strict=True):
        src = escape(str(cell.src), quote=True)
        alt = escape(cell.alt, quote=True)
        image = (
            f'<img src="{src}" alt="{alt}" width="{round(600 * cell.width / width)}" '
            'style="display:block;width:100%;height:auto;border:0">'
        )
        if target:
            href = escape(target, quote=True)
            image = f'<a href="{href}">{image}</a>'
        columns.append(
            f'<td width="{100 * cell.width / width:.4f}%" valign="top" '
            f'style="padding:0;font-size:0;line-height:0">{image}</td>'
        )
    return (
        '<table role="presentation" width="100%" border="0" cellspacing="0" cellpadding="0" '
        'style="table-layout:fixed;border-collapse:collapse"><tr>'
        + "".join(columns)
        + "</tr></table>"
    )


def render(
    blocks: list[TemplateBlock],
    unsubscribe_url: str,
    tracking: Tracking | None = None,
    fields: dict[str, str] | None = None,
) -> tuple[str, str]:
    track = tracking or Tracking()
    markup = []
    plaintext: list[str] = []
    for block in blocks:
        if block.kind == "html":
            html, text = clean_html(block.html or "", fields, track.href)
            markup.append(html)
            plaintext.append(text)
            continue
        text = personalize(block.text, fields or {})
        body = escape(text).replace("\n", "<br>")
        style = (
            f"color:{block.color};text-align:{block.align};font-size:{block.size}px;"
            f"font-weight:{'700' if block.bold else '400'};"
            f"font-style:{'italic' if block.italic else 'normal'};line-height:1.5;"
        )
        if block.kind == "artwork" and block.cells:
            # The unsubscribe link is never tracked: it must work even if tracking does not.
            hrefs = [
                unsubscribe_url
                if cell.unsubscribe
                else track.href(str(cell.href))
                if cell.href
                else None
                for cell in block.cells
            ]
            markup.append(render_artwork(block.cells, hrefs))
            plaintext.extend(
                cell.alt + (f"\n{href}" if href else "")
                for cell, href in zip(block.cells, hrefs, strict=True)
                if (cell.alt or href) and not cell.unsubscribe
            )
            continue
        link = str(block.url) if block.url else ""
        if block.kind == "button" and link:
            link = track.href(link)
        url = escape(link, quote=True)
        match block.kind:
            case "heading":
                markup.append(f'<h2 style="{style}">{body}</h2>')
            case "button":
                markup.append(
                    f'<p style="{style}"><a href="{url}" '
                    'style="display:inline-block;padding:10px 18px;background:#1d4ed8;'
                    f'color:#fff;border-radius:4px;text-decoration:none">{body}</a></p>'
                )
            case "image":
                image = (
                    f'<img src="{url}" alt="{escape(text, quote=True)}" '
                    'style="max-width:100%;height:auto">'
                )
                if block.link_url:
                    href = escape(track.href(str(block.link_url)), quote=True)
                    image = f'<a href="{href}">{image}</a>'
                markup.append(f'<p style="{style}">{image}</p>')
            case "divider":
                markup.append("<hr>")
            case _:
                markup.append(f'<p style="{style}">{body}</p>')
        plaintext.append(text + (f"\n{link}" if link else ""))
    unsubscribe = escape(unsubscribe_url, quote=True)
    if not any(cell.unsubscribe for block in blocks for cell in block.cells or []):
        markup.append(f'<p style="font-size:12px"><a href="{unsubscribe}">Unsubscribe</a></p>')
    markup.append(track.pixel())
    plaintext.append(f"Unsubscribe: {unsubscribe_url}")
    if any(block.kind == "artwork" for block in blocks):
        return (
            '<div style="max-width:600px;margin:auto;font-family:Arial,sans-serif">'
            + "".join(markup)
            + "</div>",
            "\n\n".join(plaintext),
        )
    return (
        '<div style="max-width:640px;margin:auto;padding:24px;font-family:Arial,sans-serif">'
        + "".join(markup)
        + "</div>",
        "\n\n".join(plaintext),
    )
