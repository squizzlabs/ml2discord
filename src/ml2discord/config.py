from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


DEFAULT_CALLBACK_URL = "http://127.0.0.1:8080/callback"
DEFAULT_DATASOURCE = "tranquility"
DEFAULT_POLL_INTERVAL = 60
DEFAULT_SCOPES = ["esi-mail.read_mail.v1", "esi-mail.organize_mail.v1"]
DEFAULT_STATE_DIR = Path("/data")
DEFAULT_USER_AGENT = "ml2discord/0.1.0"


load_dotenv()


class ConfigError(RuntimeError):
    pass


@dataclass(slots=True)
class AppConfig:
    client_id: str
    client_secret: str
    callback_url: str
    datasource: str
    mail_list_id: int | None
    discord_webhook: str | None
    poll_interval: int
    state_dir: Path
    user_agent: str

    @property
    def token_path(self) -> Path:
        return self.state_dir / "tokens.json"

    def ensure_state_dir(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)


def load_config(
    *,
    client_id: str | None = None,
    client_secret: str | None = None,
    callback_url: str | None = None,
    datasource: str | None = None,
    mail_list_id: int | None = None,
    discord_webhook: str | None = None,
    poll_interval: int | None = None,
    state_dir: Path | None = None,
    user_agent: str | None = None,
) -> AppConfig:
    raw_mail_list_id = mail_list_id
    if raw_mail_list_id is None:
        env_mail_list_id = os.getenv("ML2DISCORD_ML_ID")
        raw_mail_list_id = int(env_mail_list_id) if env_mail_list_id else None

    raw_poll_interval = poll_interval
    if raw_poll_interval is None:
        raw_poll_interval = int(os.getenv("ML2DISCORD_POLL_INTERVAL", DEFAULT_POLL_INTERVAL))

    resolved_state_dir = state_dir or Path(os.getenv("ML2DISCORD_STATE_DIR", str(DEFAULT_STATE_DIR)))

    return AppConfig(
        client_id=client_id or os.getenv("EVE_CLIENT_ID", ""),
        client_secret=client_secret or os.getenv("EVE_CLIENT_SECRET", ""),
        callback_url=callback_url or os.getenv("EVE_CALLBACK_URL", DEFAULT_CALLBACK_URL),
        datasource=datasource or os.getenv("ML2DISCORD_DATASOURCE", DEFAULT_DATASOURCE),
        mail_list_id=raw_mail_list_id,
        discord_webhook=discord_webhook or os.getenv("ML2DISCORD_WEBHOOK"),
        poll_interval=raw_poll_interval,
        state_dir=resolved_state_dir,
        user_agent=user_agent or os.getenv("ML2DISCORD_USER_AGENT", DEFAULT_USER_AGENT),
    )


def require_client_credentials(config: AppConfig) -> None:
    if not config.client_id or not config.client_secret:
        raise ConfigError("EVE_CLIENT_ID and EVE_CLIENT_SECRET are required.")


def require_mail_settings(config: AppConfig) -> None:
    if config.mail_list_id is None:
        raise ConfigError("Mailing list ID is required. Set ML2DISCORD_ML_ID or pass --ml-id.")
    if not config.discord_webhook:
        raise ConfigError("Discord webhook is required. Set ML2DISCORD_WEBHOOK or pass --webhook.")
