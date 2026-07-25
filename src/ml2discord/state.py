from __future__ import annotations

import json
from pathlib import Path

from ml2discord.sso import TokenSet


def load_tokens(path: Path) -> TokenSet:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return TokenSet.from_dict(payload)


def save_tokens(path: Path, token_set: TokenSet) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(token_set.to_dict(), indent=2, sort_keys=True), encoding="utf-8")
