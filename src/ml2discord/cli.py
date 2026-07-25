from __future__ import annotations

import secrets
import sys
from pathlib import Path

import typer

from ml2discord.config import (
    DEFAULT_CALLBACK_URL,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_STATE_DIR,
    DEFAULT_USER_AGENT,
    DEFAULT_SCOPES,
    ConfigError,
    load_config,
    require_client_credentials,
    require_mail_settings,
)
from ml2discord.service import MailRelayService, ServiceError
from ml2discord.sso import SSOClient, build_authorize_url, generate_pkce_pair, parse_authorization_response
from ml2discord.state import save_tokens


app = typer.Typer(add_completion=False, no_args_is_help=True)


def _build_config(
    *,
    client_id: str | None,
    client_secret: str | None,
    callback_url: str | None,
    datasource: str | None,
    mail_list_id: int | None,
    discord_webhook: str | None,
    poll_interval: int | None,
    state_dir: Path | None,
    user_agent: str | None,
):
    return load_config(
        client_id=client_id,
        client_secret=client_secret,
        callback_url=callback_url,
        datasource=datasource,
        mail_list_id=mail_list_id,
        discord_webhook=discord_webhook,
        poll_interval=poll_interval,
        state_dir=state_dir,
        user_agent=user_agent,
    )


@app.command()
def login(
    client_id: str | None = typer.Option(None, help="EVE application client ID."),
    client_secret: str | None = typer.Option(None, help="EVE application client secret."),
    callback_url: str | None = typer.Option(
        None,
        help="Registered EVE callback URL. Uses EVE_CALLBACK_URL from env when omitted.",
    ),
    state_dir: Path = typer.Option(DEFAULT_STATE_DIR, help="Directory used to persist tokens."),
    user_agent: str = typer.Option(DEFAULT_USER_AGENT, help="User-Agent header for API requests."),
) -> None:
    config = _build_config(
        client_id=client_id,
        client_secret=client_secret,
        callback_url=callback_url,
        datasource=None,
        mail_list_id=None,
        discord_webhook=None,
        poll_interval=None,
        state_dir=state_dir,
        user_agent=user_agent,
    )

    try:
        require_client_credentials(config)
    except ConfigError as exc:
        raise typer.BadParameter(str(exc)) from exc

    config.ensure_state_dir()

    code_verifier, code_challenge = generate_pkce_pair()
    state = secrets.token_urlsafe(24)
    authorize_url = build_authorize_url(
        client_id=config.client_id,
        redirect_uri=config.callback_url,
        scopes=DEFAULT_SCOPES,
        state=state,
        code_challenge=code_challenge,
    )

    typer.echo("Open this URL in a browser, complete EVE login, then paste the final redirect URL or the code.")
    typer.echo("")
    typer.echo(authorize_url)
    typer.echo("")

    raw_response = typer.prompt("Redirect URL or code")
    code = parse_authorization_response(raw_response, expected_state=state)

    sso = SSOClient(user_agent=config.user_agent)
    try:
        token_set = sso.exchange_code(
            client_id=config.client_id,
            client_secret=config.client_secret,
            redirect_uri=config.callback_url,
            code=code,
            code_verifier=code_verifier,
        )
        verified = sso.verify(token_set.access_token)
    except Exception as exc:  # noqa: BLE001
        raise typer.Exit(code=_fail(str(exc)))
    finally:
        sso.close()

    token_set.character_id = verified.get("CharacterID")
    token_set.character_name = verified.get("CharacterName")
    save_tokens(config.token_path, token_set)

    typer.echo(f"Saved tokens for {token_set.character_name} ({token_set.character_id}) to {config.token_path}")


@app.command("lists")
def list_mailing_lists(
    client_id: str | None = typer.Option(None, help="EVE application client ID."),
    client_secret: str | None = typer.Option(None, help="EVE application client secret."),
    datasource: str | None = typer.Option(None, help="ESI datasource, usually tranquility."),
    state_dir: Path = typer.Option(DEFAULT_STATE_DIR, help="Directory used to persist tokens."),
    user_agent: str = typer.Option(DEFAULT_USER_AGENT, help="User-Agent header for API requests."),
) -> None:
    config = _build_config(
        client_id=client_id,
        client_secret=client_secret,
        callback_url=None,
        datasource=datasource,
        mail_list_id=None,
        discord_webhook=None,
        poll_interval=None,
        state_dir=state_dir,
        user_agent=user_agent,
    )

    try:
        require_client_credentials(config)
        service = MailRelayService(config)
        mailing_lists = service.list_mailing_lists()
    except (ConfigError, ServiceError) as exc:
        raise typer.Exit(code=_fail(str(exc)))

    if not mailing_lists:
        typer.echo("No mailing lists found for this character.")
        return

    for mailing_list_id, name in mailing_lists:
        typer.echo(f"{mailing_list_id}\t{name}")


@app.command()
def run(
    mail_list_id: int | None = typer.Option(None, "--ml-id", help="EVE mailing list ID to watch."),
    discord_webhook: str | None = typer.Option(None, "--webhook", help="Discord webhook URL."),
    client_id: str | None = typer.Option(None, help="EVE application client ID."),
    client_secret: str | None = typer.Option(None, help="EVE application client secret."),
    callback_url: str | None = typer.Option(None, help="Registered EVE callback URL."),
    datasource: str | None = typer.Option(None, help="ESI datasource, usually tranquility."),
    poll_interval: int = typer.Option(DEFAULT_POLL_INTERVAL, help="Seconds between polling attempts."),
    state_dir: Path = typer.Option(DEFAULT_STATE_DIR, help="Directory used to persist tokens."),
    user_agent: str = typer.Option(DEFAULT_USER_AGENT, help="User-Agent header for API requests."),
    once: bool = typer.Option(False, "--once", help="Run one sync pass and exit."),
) -> None:
    config = _build_config(
        client_id=client_id,
        client_secret=client_secret,
        callback_url=callback_url,
        datasource=datasource,
        mail_list_id=mail_list_id,
        discord_webhook=discord_webhook,
        poll_interval=poll_interval,
        state_dir=state_dir,
        user_agent=user_agent,
    )

    try:
        require_client_credentials(config)
        require_mail_settings(config)
        service = MailRelayService(config)
        if once:
            result = service.sync_once()
            typer.echo(f"Posted {result.posted_count} mail(s).")
        else:
            service.run_forever()
    except (ConfigError, ServiceError) as exc:
        raise typer.Exit(code=_fail(str(exc)))


def _fail(message: str) -> int:
    typer.echo(message, err=True)
    return 1


def main() -> None:
    app()


if __name__ == "__main__":
    sys.exit(main())
