from __future__ import annotations

import time
from dataclasses import dataclass

from ml2discord.config import AppConfig
from ml2discord.discord import DiscordWebhookClient
from ml2discord.esi import ESIClient, ESIError, MailHeader
from ml2discord.formatting import render_mail
from ml2discord.sso import SSOClient, TokenSet
from ml2discord.state import load_tokens, save_tokens


class ServiceError(RuntimeError):
    pass


MIN_MAIL_POST_INTERVAL_SECONDS = 60


@dataclass(slots=True)
class SyncResult:
    posted_count: int


class MailRelayService:
    def __init__(self, config: AppConfig) -> None:
        self._config = config

    def run_forever(self) -> None:
        while True:
            result = self.sync_once()
            print(f"Posted {result.posted_count} mail(s).")
            if result.posted_count > 0:
                time.sleep(max(self._config.poll_interval, MIN_MAIL_POST_INTERVAL_SECONDS))
            else:
                time.sleep(self._config.poll_interval)

    def sync_once(self) -> SyncResult:
        tokens = self._load_and_refresh_tokens()
        character_id = _require_character_id(tokens.character_id)
        if self._config.mail_list_id is None or not self._config.discord_webhook:
            raise ServiceError("Mail settings are not configured.")

        esi = ESIClient(
            access_token=tokens.access_token,
            datasource=self._config.datasource,
            user_agent=self._config.user_agent,
        )
        discord = DiscordWebhookClient(
            webhook_url=self._config.discord_webhook,
            user_agent=self._config.user_agent,
        )

        try:
            mailing_lists = esi.list_mailing_lists(character_id)
            mailing_list_name = self._resolve_mailing_list_name(mailing_lists, self._config.mail_list_id)

            headers = list(
                esi.iter_unread_mailing_list_mail(
                    character_id=character_id,
                    mailing_list_id=self._config.mail_list_id,
                )
            )
            if not headers:
                return SyncResult(posted_count=0)
            posted_count = 0
            for header in sorted(headers, key=_mail_sort_key):
                if posted_count >= 1:
                    break
                detail = esi.get_mail(character_id=character_id, mail_id=header.mail_id)

                recipient_targets = [
                    recipient
                    for recipient in detail.recipients
                    if recipient.get("recipient_type") != "mailing_list"
                    and isinstance(recipient.get("recipient_id"), int)
                ]
                resolve_ids = {detail.sender_id}
                resolve_ids.update(recipient["recipient_id"] for recipient in recipient_targets)
                resolved_entities = esi.resolve_entities(resolve_ids)

                sender_entity = resolved_entities.get(detail.sender_id)
                sender_name = sender_entity.name if sender_entity else str(detail.sender_id)
                sender_type = sender_entity.category if sender_entity else "character"
                recipient_name_map = {
                    recipient_id: entity.name for recipient_id, entity in resolved_entities.items()
                }

                message = render_mail(
                    detail,
                    sender_name=sender_name,
                    sender_type=sender_type,
                    recipient_name_map=recipient_name_map,
                    mailing_list_name=mailing_list_name,
                    mailing_list_id=self._config.mail_list_id,
                )
                discord.post_text(message)
                esi.mark_mail_read(
                    character_id=character_id,
                    mail_id=detail.mail_id,
                    labels=detail.labels,
                )
                posted_count += 1
            return SyncResult(posted_count=posted_count)
        except ESIError as exc:
            raise ServiceError(str(exc)) from exc
        finally:
            discord.close()
            esi.close()

    def list_mailing_lists(self) -> list[tuple[int, str]]:
        tokens = self._load_and_refresh_tokens()
        character_id = _require_character_id(tokens.character_id)

        esi = ESIClient(
            access_token=tokens.access_token,
            datasource=self._config.datasource,
            user_agent=self._config.user_agent,
        )
        try:
            return [(item.mailing_list_id, item.name) for item in esi.list_mailing_lists(character_id)]
        except ESIError as exc:
            raise ServiceError(str(exc)) from exc
        finally:
            esi.close()

    def _load_and_refresh_tokens(self) -> TokenSet:
        try:
            token_set = load_tokens(self._config.token_path)
        except FileNotFoundError as exc:
            raise ServiceError(f"Token file not found at {self._config.token_path}. Run login first.") from exc

        if not token_set.is_expired():
            return token_set

        sso = SSOClient(user_agent=self._config.user_agent)
        try:
            refreshed = sso.refresh(
                client_id=self._config.client_id,
                client_secret=self._config.client_secret,
                refresh_token=token_set.refresh_token,
            )
            refreshed.character_id = token_set.character_id
            refreshed.character_name = token_set.character_name
            if not refreshed.scopes:
                refreshed.scopes = token_set.scopes
            save_tokens(self._config.token_path, refreshed)
            return refreshed
        finally:
            sso.close()

    @staticmethod
    def _resolve_mailing_list_name(mailing_lists: list, mailing_list_id: int) -> str:
        for item in mailing_lists:
            if item.mailing_list_id == mailing_list_id:
                return item.name
        raise ServiceError(
            f"Authenticated character is not subscribed to mailing list {mailing_list_id}."
        )


def _mail_sort_key(header: MailHeader) -> tuple[str, int]:
    return header.timestamp, header.mail_id


def _require_character_id(raw_value: int | str | None) -> int:
    if raw_value is None:
        raise ServiceError("Stored token is missing character metadata. Run login again.")
    try:
        character_id = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ServiceError(
            f"Stored character ID is invalid ({raw_value!r}). Run login again."
        ) from exc
    if character_id <= 0:
        raise ServiceError(
            f"Stored character ID is invalid ({character_id}). Run login again."
        )
    return character_id
