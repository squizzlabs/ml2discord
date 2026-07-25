from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from typing import Any

from markdownify import markdownify as to_markdown

from ml2discord.esi import MailDetail


STATION_TYPE_IDS = {
    14, 54, 56, 57, 58, 59, 1529, 1530, 1531, 1926, 1927, 1928, 1929, 1930, 1931,
    1932, 2071, 2496, 2497, 2498, 2499, 2500, 2501, 2502, 3864, 3865, 3866, 3867,
    3868, 3869, 3870, 3871, 3872, 4023, 4024, 9856, 9857, 9867, 9868, 9873, 10795,
    12242, 12294, 12295, 19757, 21642, 21644, 21645, 21646, 22296, 22297, 22298,
    29323, 29387, 29388, 29389, 29390, 34325, 34326, 52678, 59956, 71361, 74397,
}

CHARACTER_TYPE_IDS = {1373, 1374, 1375, 1376, 1377, 1378, 1379, 1380, 1381, 1382, 1383, 1384, 1385, 1386, 34574}


def render_mail(
    detail: MailDetail,
    *,
    sender_name: str,
    sender_type: str,
    recipient_name_map: dict[int, str] | None,
    mailing_list_name: str,
    mailing_list_id: int,
) -> str:
    sender_link = _format_zkillboard_link(sender_name, detail.sender_id, sender_type)
    to_line = _format_to_line(detail.recipients, recipient_name_map or {})
    header = [
        f"**{_escape_markdown(detail.subject)}**",
        f"From: {sender_link}",
        f"To: {to_line}",
        f"Sent: {_format_timestamp(detail.timestamp)}",
        f"Mailing List: {mailing_list_name} ({mailing_list_id})",
    ]
    body = eve_html_to_discord(detail.body)
    return "\n".join(header) + "\n\n" + (body or "_No body_")


def eve_html_to_discord(raw_html: str) -> str:
    rewritten_html = _rewrite_eve_links(raw_html or "")
    markdown = to_markdown(rewritten_html, heading_style="ATX", bullets="-")
    markdown = html.unescape(markdown)
    markdown = markdown.replace("\r\n", "\n")
    markdown = _strip_discord_invite_hyperlinks(markdown)
    markdown = _disable_link_unfurls(markdown)
    markdown = re.sub(r"\n{3,}", "\n\n", markdown)
    markdown = re.sub(r"(?i)@everyone", "@\u200beveryone", markdown)
    markdown = re.sub(r"(?i)@here", "@\u200bhere", markdown)
    return markdown.strip()


def _escape_markdown(text: str) -> str:
    return text.replace("*", r"\*").replace("`", r"\`")


def _format_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _disable_link_unfurls(markdown: str) -> str:
    # Wrap markdown link targets in angle brackets so Discord does not unfurl.
    markdown = re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        lambda match: f"[{match.group(1)}](<{match.group(2)}>)",
        markdown,
    )

    # Wrap bare URLs too. Keep trailing punctuation outside the URL wrapper.
    return re.sub(r"(?<![<\(])\bhttps?://[^\s>]+", _wrap_bare_url, markdown)


def _rewrite_eve_links(raw_html: str) -> str:
    html = raw_html

    html = re.sub(
        r'href="killReport:(\d+):[^"]+"',
        r'href="https://zkillboard.com/kill/\1/"',
        html,
    )
    html = re.sub(r'href="showinfo:4//(\d+)[^"]*"', r'href="https://zkillboard.com/constellation/\1/"', html)
    html = re.sub(r'href="showinfo:3//(\d+)[^"]*"', r'href="https://zkillboard.com/region/\1/"', html)
    html = re.sub(r'href="showinfo:5//(\d+)[^"]*"', r'href="https://zkillboard.com/system/\1/"', html)
    html = re.sub(r'href="showinfo:47466//(\d+)[^"]*"', r'href="https://zkillboard.com/item/\1/"', html)
    html = re.sub(r'href="showinfo:2//(\d+)[^"]*"', r'href="https://zkillboard.com/corporation/\1/"', html)
    html = re.sub(r'href="showinfo:16159//(\d+)[^"]*"', r'href="https://zkillboard.com/alliance/\1/"', html)
    html = re.sub(r'href="showinfo:30//(\d+)[^"]*"', r'href="https://zkillboard.com/faction/\1/"', html)

    for type_id in STATION_TYPE_IDS:
        html = re.sub(
            rf'href="showinfo:{type_id}//(\d+)[^"]*"',
            r'href="https://zkillboard.com/location/\1/"',
            html,
        )

    for type_id in CHARACTER_TYPE_IDS:
        html = re.sub(
            rf'href="showinfo:{type_id}//(\d+)[^"]*"',
            r'href="https://zkillboard.com/character/\1/"',
            html,
        )

    html = re.sub(r'href="showInfo:(\d+)[^"]*"', r'href="https://zkillboard.com/item/\1/"', html, flags=re.IGNORECASE)

    # Remove unsupported in-game link protocols so only visible text remains.
    html = re.sub(r'\s+href="(?:opportunity:|localsvc:|helpPointer:)[^"]*"', "", html, flags=re.IGNORECASE)
    html = re.sub(r'\s+href="showinfo:[^"]*"', "", html, flags=re.IGNORECASE)

    return html


def _strip_discord_invite_hyperlinks(markdown: str) -> str:
    invite_url_pattern = r"https?://(?:www\.)?(?:discord\.gg|discord(?:app)?\.com/invite)/[^)\s>]+"

    # Keep the visible link text but remove hyperlinking for markdown links.
    markdown = re.sub(
        rf"\[([^\]]+)\]\(({invite_url_pattern})\)",
        lambda match: match.group(1),
        markdown,
        flags=re.IGNORECASE,
    )

    # For bare invite URLs, keep readable text but break auto-linking.
    return re.sub(
        invite_url_pattern,
        _dehyperlink_invite_url,
        markdown,
        flags=re.IGNORECASE,
    )


def _wrap_bare_url(match: re.Match[str]) -> str:
    value = match.group(0)
    suffix = ""
    while value and value[-1] in ".,;:!?)]":
        suffix = value[-1] + suffix
        value = value[:-1]
    return f"<{value}>{suffix}"


def _dehyperlink_invite_url(match: re.Match[str]) -> str:
    value = match.group(0)
    suffix = ""
    while value and value[-1] in ".,;:!?)]":
        suffix = value[-1] + suffix
        value = value[:-1]

    # Preserve readable text while preventing Discord from unfurling invite links.
    value = re.sub(r"(?i)discord\.gg", "discord.\u200bgg", value)
    value = re.sub(r"(?i)discordapp\.com", "discordapp.\u200bcom", value)
    value = re.sub(r"(?i)discord\.com", "discord.\u200bcom", value)
    return value + suffix


def _format_to_line(recipients: list[dict[str, Any]], recipient_name_map: dict[int, str]) -> str:
    entries: list[str] = []
    for recipient in recipients:
        recipient_type = recipient.get("recipient_type")
        if recipient_type == "mailing_list":
            continue
        recipient_id = recipient.get("recipient_id")
        if not isinstance(recipient_id, int):
            continue
        recipient_name = recipient_name_map.get(recipient_id, str(recipient_id))
        entries.append(_format_zkillboard_link(recipient_name, recipient_id, str(recipient_type or "")))
    return ", ".join(entries) if entries else "(non-mailing-list recipient unavailable)"


def _format_zkillboard_link(name: str, entity_id: int, entity_type: str) -> str:
    url = _zkillboard_url(entity_id, entity_type)
    label = f"{name} ({entity_id})"
    if not url:
        return label
    return f"[{label}](<{url}>)"


def _zkillboard_url(entity_id: int, entity_type: str) -> str | None:
    normalized = (entity_type or "").lower()
    if normalized == "character":
        return f"https://zkillboard.com/character/{entity_id}/"
    if normalized == "corporation":
        return f"https://zkillboard.com/corporation/{entity_id}/"
    if normalized == "alliance":
        return f"https://zkillboard.com/alliance/{entity_id}/"
    return None
