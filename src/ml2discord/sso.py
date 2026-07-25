from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx


AUTHORIZE_URL = "https://login.eveonline.com/v2/oauth/authorize"
TOKEN_URL = "https://login.eveonline.com/v2/oauth/token"
VERIFY_URL = "https://login.eveonline.com/v2/oauth/verify"


class SSOError(RuntimeError):
    pass


@dataclass(slots=True)
class TokenSet:
    access_token: str
    refresh_token: str
    expires_at: str
    token_type: str = "Bearer"
    scopes: list[str] | None = None
    character_id: int | None = None
    character_name: str | None = None

    def is_expired(self, skew_seconds: int = 60) -> bool:
        expires_at = datetime.fromisoformat(self.expires_at)
        return datetime.now(UTC) + timedelta(seconds=skew_seconds) >= expires_at

    def to_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "token_type": self.token_type,
            "scopes": self.scopes or [],
            "character_id": self.character_id,
            "character_name": self.character_name,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TokenSet":
        return cls(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            expires_at=data["expires_at"],
            token_type=data.get("token_type", "Bearer"),
            scopes=list(data.get("scopes") or []),
            character_id=data.get("character_id"),
            character_name=data.get("character_name"),
        )


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge_bytes = hashlib.sha256(verifier.encode("utf-8")).digest()
    challenge = base64.urlsafe_b64encode(challenge_bytes).decode("utf-8").rstrip("=")
    return verifier, challenge


def build_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    scopes: list[str],
    state: str,
    code_challenge: str,
) -> str:
    query = urlencode(
        {
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "scope": " ".join(scopes),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def parse_authorization_response(raw_value: str, expected_state: str | None = None) -> str:
    stripped = raw_value.strip()
    if stripped.startswith("http://") or stripped.startswith("https://"):
        parsed = urlparse(stripped)
        query = parse_qs(parsed.query)
        if "error" in query:
            raise SSOError(f"SSO returned error: {query['error'][0]}")
        code = query.get("code", [None])[0]
        state = query.get("state", [None])[0]
        if not code:
            raise SSOError("Redirect URL did not contain an authorization code.")
        if expected_state and state != expected_state:
            raise SSOError("OAuth state did not match. Aborting.")
        return code
    return stripped


class SSOClient:
    def __init__(self, *, user_agent: str) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=30.0,
        )

    def close(self) -> None:
        self._client.close()

    def exchange_code(
        self,
        *,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        code: str,
        code_verifier: str,
    ) -> TokenSet:
        response = self._client.post(
            TOKEN_URL,
            auth=(client_id, client_secret),
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
        )
        return self._parse_token_response(response)

    def refresh(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
    ) -> TokenSet:
        response = self._client.post(
            TOKEN_URL,
            auth=(client_id, client_secret),
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )
        return self._parse_token_response(response)

    def verify(self, access_token: str) -> dict[str, Any]:
        response = self._client.get(VERIFY_URL, headers={"Authorization": f"Bearer {access_token}"})
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise SSOError(f"Failed to verify token: {exc.response.text}") from exc
        return response.json()

    def _parse_token_response(self, response: httpx.Response) -> TokenSet:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise SSOError(f"SSO token request failed: {exc.response.text}") from exc

        payload = response.json()
        expires_at = datetime.now(UTC) + timedelta(seconds=int(payload["expires_in"]))
        scopes = payload.get("scope", "")
        return TokenSet(
            access_token=payload["access_token"],
            refresh_token=payload["refresh_token"],
            expires_at=expires_at.isoformat(),
            token_type=payload.get("token_type", "Bearer"),
            scopes=scopes.split() if scopes else [],
        )
