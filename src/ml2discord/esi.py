from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Iterable

import httpx


ESI_BASE_URL = "https://esi.evetech.net"


class ESIError(RuntimeError):
    pass


@dataclass(slots=True)
class ResolvedEntity:
    entity_id: int
    name: str
    category: str


@dataclass(slots=True)
class MailingList:
    mailing_list_id: int
    name: str


@dataclass(slots=True)
class MailHeader:
    mail_id: int
    sender_id: int
    subject: str
    timestamp: str
    is_read: bool
    labels: list[int]
    recipients: list[dict[str, Any]]


@dataclass(slots=True)
class MailDetail:
    mail_id: int
    sender_id: int
    subject: str
    timestamp: str
    body: str
    labels: list[int]
    read: bool
    recipients: list[dict[str, Any]]


class ESIClient:
    def __init__(self, *, access_token: str, datasource: str, user_agent: str) -> None:
        self._access_token = access_token
        self._datasource = datasource
        self._client = httpx.Client(
            base_url=ESI_BASE_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "User-Agent": user_agent,
                "Accept": "application/json",
            },
            timeout=30.0,
        )

    def close(self) -> None:
        self._client.close()

    def list_mailing_lists(self, character_id: int) -> list[MailingList]:
        response = self._request("GET", f"/characters/{character_id}/mail/lists/")
        return [
            MailingList(mailing_list_id=item["mailing_list_id"], name=item["name"])
            for item in response.json()
        ]

    def iter_unread_mailing_list_mail(self, *, character_id: int, mailing_list_id: int) -> Iterable[MailHeader]:
        last_mail_id: int | None = None
        seen_mail_ids: set[int] = set()

        while True:
            params = {"datasource": self._datasource}
            if last_mail_id is not None:
                params["last_mail_id"] = str(last_mail_id)
            response = self._request("GET", f"/characters/{character_id}/mail/", params=params)
            payload = response.json()
            if not payload:
                return

            page_headers: list[MailHeader] = []
            for item in payload:
                mail_id = item["mail_id"]
                if mail_id in seen_mail_ids:
                    continue
                seen_mail_ids.add(mail_id)
                header = MailHeader(
                    mail_id=mail_id,
                    sender_id=item["from"],
                    subject=item["subject"],
                    timestamp=item["timestamp"],
                    is_read=item.get("is_read", False),
                    labels=list(item.get("labels") or []),
                    recipients=list(item.get("recipients") or []),
                )
                page_headers.append(header)
                if not header.is_read and _contains_mailing_list(header.recipients, mailing_list_id):
                    yield header

            if len(payload) < 50:
                return
            if not page_headers:
                return
            last_mail_id = min(header.mail_id for header in page_headers)

    def get_mail(self, *, character_id: int, mail_id: int) -> MailDetail:
        response = self._request("GET", f"/characters/{character_id}/mail/{mail_id}/")
        item = response.json()
        return MailDetail(
            mail_id=mail_id,
            sender_id=item["from"],
            subject=item["subject"],
            timestamp=item["timestamp"],
            body=item.get("body", ""),
            labels=list(item.get("labels") or []),
            read=item.get("read", False),
            recipients=list(item.get("recipients") or []),
        )

    def mark_mail_read(self, *, character_id: int, mail_id: int, labels: list[int]) -> None:
        self._request(
            "PUT",
            f"/characters/{character_id}/mail/{mail_id}/",
            json={"read": True, "labels": labels},
            expected_status=(204,),
        )

    def resolve_names(self, ids: Iterable[int]) -> dict[int, str]:
        entities = self.resolve_entities(ids)
        return {entity_id: entity.name for entity_id, entity in entities.items()}

    def resolve_entities(self, ids: Iterable[int]) -> dict[int, ResolvedEntity]:
        unique_ids = sorted({identifier for identifier in ids if identifier})
        if not unique_ids:
            return {}
        response = self._request(
            "POST",
            "/universe/names/",
            headers={"Authorization": None},
            json=unique_ids,
        )
        resolved: dict[int, ResolvedEntity] = {}
        for item in response.json():
            resolved[item["id"]] = ResolvedEntity(
                entity_id=item["id"],
                name=item["name"],
                category=item.get("category", ""),
            )
        return resolved

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str | None] | None = None,
        json: Any | None = None,
        expected_status: tuple[int, ...] = (200,),
    ) -> httpx.Response:
        merged_params = {"datasource": self._datasource}
        if params:
            merged_params.update(params)

        request_headers = {}
        if headers:
            for key, value in headers.items():
                if value is None:
                    continue
                request_headers[key] = value

        full_url = str(
            self._client.build_request(
                method,
                path,
                params=merged_params,
                headers=request_headers,
                json=json,
            ).url
        )

        for attempt in range(5):
            try:
                response = self._client.request(
                    method,
                    path,
                    params=merged_params,
                    headers=request_headers,
                    json=json,
                )
            except httpx.RequestError as exc:
                raise ESIError(
                    "ESI request could not be sent. "
                    f"URL={full_url} error={exc.__class__.__name__}: {exc}"
                ) from exc
            if response.status_code in expected_status:
                return response
            if response.status_code in {420, 429, 502, 503, 504}:
                delay = _retry_delay(response, attempt)
                time.sleep(delay)
                continue
            if response.status_code == 401:
                raise ESIError(
                    "EVE access token is invalid or expired. Re-run `login` to refresh stored credentials."
                )
            if response.status_code == 403:
                raise ESIError(
                    "EVE request was forbidden (403). Ensure your token includes scope "
                    "`esi-mail.read_mail.v1` and re-run `login`. "
                    f"Server response: {_short_error_text(response)}"
                )
            raise ESIError(
                f"ESI request failed: {response.status_code} URL={full_url} response={_short_error_text(response)}"
            )

        raise ESIError(f"ESI request failed after retries: {method} URL={full_url}")


def _contains_mailing_list(recipients: list[dict[str, Any]], mailing_list_id: int) -> bool:
    for recipient in recipients:
        if recipient.get("recipient_type") == "mailing_list" and recipient.get("recipient_id") == mailing_list_id:
            return True
    return False


def _retry_delay(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            return max(float(retry_after), 1.0)
        except ValueError:
            pass
    error_limit_reset = response.headers.get("X-Esi-Error-Limit-Reset")
    if error_limit_reset:
        try:
            return max(float(error_limit_reset), 1.0)
        except ValueError:
            pass
    return min(2**attempt, 30)


def _short_error_text(response: httpx.Response, limit: int = 240) -> str:
    text = response.text.strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."
