from __future__ import annotations

import time

import httpx


DISCORD_MESSAGE_LIMIT = 2000


class DiscordError(RuntimeError):
    pass


class DiscordWebhookClient:
    def __init__(self, *, webhook_url: str, user_agent: str) -> None:
        self._webhook_url = webhook_url
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=30.0,
        )

    def close(self) -> None:
        self._client.close()

    def post_text(self, text: str) -> None:
        for chunk in chunk_text(text, DISCORD_MESSAGE_LIMIT):
            self._post_chunk(chunk)

    def _post_chunk(self, chunk: str) -> None:
        payload = {"content": chunk}
        for attempt in range(6):
            response = self._client.post(f"{self._webhook_url}?wait=true", json=payload)
            if response.status_code in {200, 204}:
                return
            if response.status_code == 429:
                retry_after = response.json().get("retry_after", 1)
                time.sleep(max(float(retry_after), 1.0))
                continue
            if response.status_code in {500, 502, 503, 504}:
                time.sleep(min(2**attempt, 30))
                continue
            raise DiscordError(f"Discord webhook failed: {response.status_code} {response.text}")
        raise DiscordError("Discord webhook failed after retries.")


def chunk_text(text: str, limit: int) -> list[str]:
    normalized = text.strip()
    if not normalized:
        return []
    if len(normalized) <= limit:
        return [normalized]

    chunks: list[str] = []
    current = ""
    for paragraph in normalized.split("\n\n"):
        candidate = paragraph if not current else f"{current}\n\n{paragraph}"
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        if len(paragraph) <= limit:
            current = paragraph
            continue
        pieces = _split_long_block(paragraph, limit)
        if pieces:
            # Keep the last piece open so the next paragraph can still fit into
            # the same webhook message when possible.
            chunks.extend(pieces[:-1])
            current = pieces[-1]

    if current:
        chunks.append(current)
    return chunks


def _split_long_block(block: str, limit: int) -> list[str]:
    pieces: list[str] = []
    remaining = block
    while len(remaining) > limit:
        split_at = remaining.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = remaining.rfind(" ", 0, limit)
        if split_at <= 0:
            split_at = limit
        pieces.append(remaining[:split_at].rstrip())
        remaining = remaining[split_at:].lstrip()
    if remaining:
        pieces.append(remaining)
    return pieces
