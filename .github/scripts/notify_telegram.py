#!/usr/bin/env python3
"""Send a Telegram message about a proposed release update PR.

Only a one-way notification with a URL button is used here, so no webhook or
long-running bot server is needed. If TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are
not configured, the script just skips sending and exits successfully.
"""

from __future__ import annotations

import html
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_FILE = ROOT / "data" / "release.json"
TIMEOUT = 25


def load_release() -> dict:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def telegram_call(token: str, method: str, params: dict) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": "yiisite-release-bot/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def main() -> int:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    pr_url = (os.environ.get("PR_URL") or "").strip()

    if not token or not chat_id:
        print("Telegram secrets are not configured; skipping notification.")
        return 0
    if not pr_url:
        print("PR_URL is empty; skipping Telegram notification.")
        return 0

    release = load_release()
    title = release.get("title", "Новый релиз")
    description = "\n".join(release.get("description", [])[:3])
    listen_url = release.get("listen_url", "")
    source_url = release.get("source_url", "")
    cover_url = release.get("cover_source_url", "")

    text_parts = [
        "🆕 <b>Похоже, вышел новый релиз</b>",
        f"<b>{html.escape(title)}</b>",
    ]
    if description:
        text_parts.append(html.escape(description))
    if listen_url:
        text_parts.append(f'<a href="{html.escape(listen_url, quote=True)}">Слушать</a>')
    if source_url:
        text_parts.append(f'<a href="{html.escape(source_url, quote=True)}">Пост в Telegram</a>')
    text_parts.append(
        "Проверь изменения и нажми кнопку ниже — откроется PR.\n"
        "Если всё верно, смержи его (Merge pull request): сайт обновится "
        "в течение ~5 минут. Если скрипт ошибся — закрой PR без мержа, "
        "и этот релиз больше не будет предлагаться."
    )
    text = "\n\n".join(text_parts)
    if len(text) > 1024:
        text = text[:1010].rstrip() + "…"

    keyboard = {
        "inline_keyboard": [
            [{"text": "✅ Проверить и подтвердить", "url": pr_url}],
        ]
    }

    sent = False
    errors = []
    if cover_url:
        try:
            result = telegram_call(
                token,
                "sendPhoto",
                {
                    "chat_id": chat_id,
                    "photo": cover_url,
                    "caption": text,
                    "parse_mode": "HTML",
                    "reply_markup": json.dumps(keyboard, ensure_ascii=False),
                },
            )
            sent = bool(result.get("ok"))
            if not sent:
                errors.append(str(result))
        except Exception as exc:  # noqa: BLE001 - fall back to a text message
            errors.append(f"sendPhoto: {exc}")

    if not sent:
        try:
            result = telegram_call(
                token,
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": text,
                    "disable_web_page_preview": "true",
                    "parse_mode": "HTML",
                    "reply_markup": json.dumps(keyboard, ensure_ascii=False),
                },
            )
            sent = bool(result.get("ok"))
            if not sent:
                errors.append(str(result))
        except Exception as exc:  # noqa: BLE001 - report but do not fail the workflow
            errors.append(f"sendMessage: {exc}")

    if sent:
        print("Telegram notification sent.")
    else:
        print("Telegram notification failed:", "; ".join(errors), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
