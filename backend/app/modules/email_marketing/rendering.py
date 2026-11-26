from html import escape

from app.modules.email_marketing.schemas import ArtworkCell, TemplateBlock


def render_artwork(cells: list[ArtworkCell], unsubscribe_url: str) -> str:
    width = sum(cell.width for cell in cells)
    columns = []
    for cell in cells:
        src = escape(str(cell.src), quote=True)
        alt = escape(cell.alt, quote=True)
        image = (
            f'<img src="{src}" alt="{alt}" width="{round(600 * cell.width / width)}" '
            'style="display:block;width:100%;height:auto;border:0">'
        )
        target = unsubscribe_url if cell.unsubscribe else cell.href
        if target:
            href = escape(str(target), quote=True)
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


def render(blocks: list[TemplateBlock], unsubscribe_url: str) -> tuple[str, str]:
    markup = []
    plaintext = []
    for block in blocks:
        url = escape(str(block.url), quote=True) if block.url else ""
        body = escape(block.text).replace("\n", "<br>")
        style = (
            f"color:{block.color};text-align:{block.align};font-size:{block.size}px;"
            f"font-weight:{'700' if block.bold else '400'};"
            f"font-style:{'italic' if block.italic else 'normal'};line-height:1.5;"
        )
        if block.kind == "artwork" and block.cells:
            markup.append(render_artwork(block.cells, unsubscribe_url))
            plaintext.extend(
                cell.alt + (f"\n{cell.href}" if cell.href else "")
                for cell in block.cells
                if (cell.alt or cell.href) and not cell.unsubscribe
            )
            continue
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
                markup.append(
                    f'<p style="{style}"><img src="{url}" alt="{escape(block.text, quote=True)}" '
                    'style="max-width:100%;height:auto"></p>'
                )
            case "divider":
                markup.append("<hr>")
            case _:
                markup.append(f'<p style="{style}">{body}</p>')
        plaintext.append(block.text + (f"\n{block.url}" if block.url else ""))
    link = escape(unsubscribe_url, quote=True)
    if not any(cell.unsubscribe for block in blocks for cell in block.cells or []):
        markup.append(f'<p style="font-size:12px"><a href="{link}">Unsubscribe</a></p>')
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
