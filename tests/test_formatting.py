from ml2discord.esi import MailDetail
from ml2discord.formatting import eve_html_to_discord, render_mail


def test_eve_html_to_discord_sanitizes_mentions() -> None:
    rendered = eve_html_to_discord("<p>Hello <strong>capsuleers</strong> @everyone</p>")

    assert "**capsuleers**" in rendered
    assert "@\u200beveryone" in rendered


def test_eve_html_to_discord_wraps_bare_url() -> None:
    rendered = eve_html_to_discord("<p>Read https://example.com/path?q=1.</p>")

    assert "<https://example.com/path?q=1>." in rendered


def test_eve_html_to_discord_wraps_markdown_link_target() -> None:
    rendered = eve_html_to_discord('<p><a href="https://example.com/docs">docs</a></p>')

    assert "[docs](<https://example.com/docs>)" in rendered


def test_eve_html_to_discord_strips_discord_invite_markdown_link() -> None:
    rendered = eve_html_to_discord('<p><a href="https://discord.gg/abc123">Join Discord</a></p>')

    assert "Join Discord" in rendered
    assert "discord.gg/abc123" not in rendered


def test_eve_html_to_discord_dehyperlinks_bare_discord_invite() -> None:
    rendered = eve_html_to_discord("<p>Invite: https://discord.gg/abc123</p>")

    assert "discord.\u200bgg/abc123" in rendered
    assert "<https://discord.gg/abc123>" not in rendered


def test_eve_html_to_discord_rewrites_showinfo_character_link() -> None:
    rendered = eve_html_to_discord('<p><a href="showinfo:1373//90000001">Pilot</a></p>')

    assert "[Pilot](<https://zkillboard.com/character/90000001/>)" in rendered


def test_eve_html_to_discord_rewrites_kill_report_link() -> None:
    rendered = eve_html_to_discord('<p><a href="killReport:123456:0">Kill</a></p>')

    assert "[Kill](<https://zkillboard.com/kill/123456/>)" in rendered


def test_eve_html_to_discord_maps_generic_showinfo_link_to_item() -> None:
    rendered = eve_html_to_discord('<p><a href="showinfo:99999//123">Mystery</a></p>')

    assert "[Mystery](<https://zkillboard.com/item/99999/>)" in rendered


def test_render_mail_includes_metadata() -> None:
    detail = MailDetail(
        mail_id=1,
        sender_id=99,
        subject="Ping",
        timestamp="2026-07-24T12:00:00Z",
        body="<p>Status update</p>",
        labels=[],
        read=False,
        recipients=[
            {"recipient_type": "mailing_list", "recipient_id": 123},
            {"recipient_type": "character", "recipient_id": 88},
            {"recipient_type": "corporation", "recipient_id": 77},
        ],
    )

    rendered = render_mail(
        detail,
        sender_name="Sender",
        sender_type="character",
        recipient_name_map={88: "Pilot", 77: "CorpName"},
        mailing_list_name="Ops",
        mailing_list_id=123,
    )

    assert "**Ping**" in rendered
    assert "From: [Sender (99)](<https://zkillboard.com/character/99/>)" in rendered
    assert "To: [Pilot (88)](<https://zkillboard.com/character/88/>), [CorpName (77)](<https://zkillboard.com/corporation/77/>)" in rendered
    assert "Mailing List: Ops (123)" in rendered
    assert "Status update" in rendered
