# ml2discord

> Note: This app was completely written by AI slop with little care for how the code works; the goal was simply to get the job done.
>
> License vibe from the author: I don't care, use it however you want.

CLI-first EVE Online mail relay that watches unread mails addressed to one mailing list and forwards them to a Discord webhook.

The app:

- uses EVE SSO v2 with authorization code plus PKCE
- stores access and refresh tokens on disk so the poller can refresh automatically
- fetches unread mail headers and details through ESI
- filters to mails sent to one mailing list ID
- converts HTML mail bodies to Discord-friendly Markdown
- posts to a Discord webhook while respecting Discord size and rate limits
- marks mail as read only after the Discord post succeeds

## Why the login flow works this way

EVE SSO does not expose a password grant or device-code flow in its OAuth metadata. That means a fully browserless username/password/2FA login is not supported by the official SSO. This project keeps the flow CLI-first by:

1. printing the authorization URL in the terminal
2. letting you open it in any browser
3. asking you to paste the final redirect URL or the authorization code back into the CLI

That avoids embedding a web UI in the app while staying inside the supported OAuth flow.

## Required EVE app settings

Create an EVE application and configure:

- callback URL: `http://localhost:8080/callback` (the port can be whatever you want, as long as it doesn't work)
- scopes:
  - `esi-mail.read_mail.v1`
  - `esi-mail.organize_mail.v1`

The app also needs your EVE application client ID and client secret.

## Environment

Copy `.env.example` to `.env` and fill in the values.

## Local usage

Install:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -e '.[dev]'
```

Log in and store tokens under `./data`:

```bash
ml2discord login --state-dir ./data
```

List mailing lists visible to the authenticated character:

```bash
ml2discord lists --state-dir ./data
```

Run one sync pass:

```bash
ml2discord run --state-dir ./data --once
```

Run continuously:

```bash
ml2discord run --state-dir ./data
```

## Docker

Build:

```bash
docker build -t ml2discord .
```

Interactive login:

```bash
docker run --rm -it \
  --env-file .env \
  -v "$PWD/data:/data" \
  ml2discord login
```

List mailing lists:

```bash
docker run --rm -it \
  --env-file .env \
  -v "$PWD/data:/data" \
  ml2discord lists
```

Run the poller:

```bash
docker run -d \
  --name ml2discord \
  --restart unless-stopped \
  --env-file .env \
  -v "$PWD/data:/data" \
  ml2discord run
```

Using Compose:

```bash
docker compose run --rm app login
docker compose up -d app
```

## Notes

- The poller only marks mail as read after every Discord chunk is accepted.
- If a Discord post fails, the mail remains unread and will be retried on the next run.
- Mailing list membership is validated against the authenticated character before polling.

## License

This project is released under The Unlicense (public domain dedication). See the [UNLICENSE](UNLICENSE) file.
