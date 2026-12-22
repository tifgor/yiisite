#!/usr/bin/env python3
"""Detect the latest YELTSIN IS ILLUMINATI release from the public Telegram
channel + BandLink and update data/release.json (and the cover image).

The script only uses the Python standard library so it can run both on GitHub
Actions and on the reg.ru hosting if needed later.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_FILE = ROOT / "data" / "release.json"
IMG_DIR = ROOT / "img"

CHANNEL = "yeltsinisilluminati"
TG_BASE = f"https://t.me/s/{CHANNEL}"
USER_AGENT = (
    "Mozilla/5.0 (compatible; yiisite-release-bot/1.0; "
    "+https://yeltsinisilluminati.com)"
)
TIMEOUT = 25

BANDLINK_RE = re.compile(r"https?://band\.link/[A-Za-z0-9_-]+")
OTHER_RELEASE_RE = re.compile(
    r"https?://(?:"
    r"music\.yandex\.(?:ru|com)/album/\d+(?:/track/\d+)?"
    r"|open\.spotify\.com/(?:track|album)/[A-Za-z0-9]+"
    r"|[A-Za-z0-9.-]+\.bandcamp\.com/(?:track|album)/[A-Za-z0-9-]+"
    r")"
)
RELEASE_WORD_RE = re.compile(
    r"(?:сингл|альбом|релиз|сборник|саундтрек|\bEP\b|\bLP\b|новый\s+трек)",
    re.IGNORECASE,
)
RELEASE_LINE_RE = re.compile(
    r"\b(?:сингл|альбом|релиз|сборник|саундтрек|EP|LP|трек)\b", re.IGNORECASE
)
GENERIC_RELEASE_LINE_RE = re.compile(
    r"^\s*(?:новый\s+(?:трек|релиз|альбом|сингл)|"
    r"вышел\s+(?:новый\s+)?(?:трек|релиз|альбом|сингл))\s*[!.]*\s*$",
    re.IGNORECASE,
)

COMPARE_KEYS = (
    "title",
    "description",
    "cover_source_url",
    "listen_url",
    "listen_label",
    "tracklist_url",
    "tracklist_label",
    "player_title",
    "extra_link_url",
    "extra_link_text",
    "source_url",
    "source_date",
)

MSG_START_RE = re.compile(
    r'<div class="tgme_widget_message\b[^>]*data-post="([^"]+)"'
)


def fetch(url: str) -> tuple[bytes, dict[str, str]]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "ru,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read(), {k.lower(): v for k, v in resp.headers.items()}


def set_output(name: str, value: str) -> None:
    """Write a step output when running inside GitHub Actions."""
    output_file = os.environ.get("GITHUB_OUTPUT")
    if not output_file:
        return
    value = str(value).replace("\r", " ").replace("\n", " ")
    with open(output_file, "a", encoding="utf-8") as fh:
        fh.write(f"{name}={value}\n")


def parse_messages(page: str) -> list[dict]:
    starts = list(MSG_START_RE.finditer(page))
    messages = []
    for index, match in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(page)
        block = page[match.start() : end]
        post = match.group(1)
        try:
            msg_id = int(post.rsplit("/", 1)[-1])
        except ValueError:
            continue

        date_match = re.search(r'<time datetime="([^"]+)"', block)
        text = ""
        text_match = re.search(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            block,
            re.DOTALL,
        )
        if text_match:
            raw = text_match.group(1)
            raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
            raw = re.sub(r"</blockquote>", "\n", raw, flags=re.IGNORECASE)
            raw = re.sub(r"<[^>]+>", "", raw)
            text = html.unescape(raw).replace("\xa0", " ")
            text = "\n".join(
                re.sub(r"[ \t]+", " ", line).strip()
                for line in text.splitlines()
            ).strip()

        links = [
            html.unescape(link)
            for link in re.findall(r'href="([^"]+)"', block)
        ]
        messages.append(
            {
                "id": msg_id,
                "post": post,
                "url": f"https://t.me/{post}",
                "date": date_match.group(1) if date_match else "",
                "text": text,
                "links": links,
            }
        )
    return messages


def collect_messages(max_pages: int = 3) -> list[dict]:
    """Read the public Telegram preview, paginating backwards when needed."""
    url = TG_BASE
    seen: set[int] = set()
    collected: list[dict] = []
    for _ in range(max_pages):
        page_bytes, _ = fetch(url)
        page = page_bytes.decode("utf-8", "replace")
        messages = parse_messages(page)
        new_messages = [m for m in messages if m["id"] not in seen]
        if not new_messages:
            break
        seen.update(m["id"] for m in new_messages)
        collected.extend(new_messages)

        oldest = min(m["id"] for m in messages)
        before_match = re.search(
            rf'href="(/s/{re.escape(CHANNEL)}\?before={oldest})"', page
        )
        if not before_match:
            break
        url = "https://t.me" + html.unescape(before_match.group(1))
    return sorted(collected, key=lambda m: m["id"], reverse=True)


def extract_links(message: dict) -> list[str]:
    links = list(message["links"])
    links.extend(re.findall(r"https?://[^\s<>\"']+", message["text"]))
    result = []
    for link in links:
        link = link.strip().rstrip(".,);!")
        if link and link not in result:
            result.append(link)
    return result


def find_release(messages: list[dict]) -> tuple[dict, str] | None:
    for message in messages:
        if not message["text"] and not message["links"]:
            continue
        links = extract_links(message)

        for link in links:
            match = BANDLINK_RE.match(link)
            if match:
                return message, match.group(0)

        # Fallback for releases announced only via streaming platforms.
        if RELEASE_WORD_RE.search(message["text"]):
            for link in links:
                match = OTHER_RELEASE_RE.match(link)
                if match:
                    return message, match.group(0)
    return None


def get_meta(page: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    attr_re = re.compile(
        r'([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')'
    )
    for tag in re.findall(r"<meta\b[^>]*>", page, flags=re.IGNORECASE):
        attrs: dict[str, str] = {}
        for key, double_value, single_value in attr_re.findall(tag):
            value = double_value if double_value else single_value
            attrs[key.lower()] = html.unescape(value)
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key and "content" in attrs:
            meta[key] = attrs["content"]
    return meta


def clean_title(raw: str) -> str:
    title = html.unescape(raw or "").strip()
    title = re.sub(r"\s*\|\s*BandLink\s*$", "", title, flags=re.IGNORECASE)
    title = re.sub(
        r"\s*[—–-]\s*(?:Яндекс Музыка|Yandex Music|Spotify|Bandcamp)\s*$",
        "",
        title,
        flags=re.IGNORECASE,
    )
    if " — " in title or " - " in title:
        sep = " — " if " — " in title else " - "
        left, right = title.split(sep, 1)
        if "yeltsin is illuminati" in left.casefold():
            title = right.strip()
        elif "yeltsin is illuminati" in right.casefold():
            title = left.strip()
    return title.strip() or html.unescape(raw or "").strip()


def extract_description(text: str) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(r"https?://\S+", "", line).strip()
        line = re.sub(r"\s+", " ", line).strip(" :—-")
        if not line or line.startswith("#"):
            continue
        low = line.casefold()
        if low.startswith(("обложка", "слушать", "cover", "listen")):
            continue
        if "yeltsin is illuminati" in low:
            continue
        if GENERIC_RELEASE_LINE_RE.match(line):
            continue
        if RELEASE_LINE_RE.search(line) and len(line) <= 300:
            lines.append(line)
        if len(lines) >= 4:
            break
    return lines or ["Новый релиз уже на всех площадках"]


def guess_extension(url: str, content_type: str) -> str:
    by_type = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }
    media_type = (content_type or "").split(";")[0].strip().lower()
    if media_type in by_type:
        return by_type[media_type]
    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
    if suffix == ".jpeg":
        suffix = ".jpg"
    if suffix in {".jpg", ".png", ".webp", ".gif"}:
        return suffix
    return ".jpg"


def optimize_cover(cover_bytes: bytes) -> bytes | None:
    """Resize/recompress the cover to a web-friendly JPEG when Pillow is installed.

    BandLink covers can be 20+ MB PNGs, which are too heavy for the site and
    git history. Pillow is installed in GitHub Actions; on hosts without it the
    original image is used as a fallback.
    """
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        with Image.open(io.BytesIO(cover_bytes)) as image:
            image = image.convert("RGB")
            resample = getattr(Image, "Resampling", Image).LANCZOS
            image.thumbnail((1200, 1200), resample)
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True)
            return output.getvalue()
    except Exception as exc:  # noqa: BLE001 - keep original image on any decoding issue
        print(f"WARNING: could not optimize cover ({exc}); using original image")
        return None


def apply_cover(candidate: dict, dry_run: bool) -> dict:
    cover_url = candidate.get("cover_source_url", "")
    if not cover_url:
        return candidate

    cover_bytes, headers = fetch(cover_url)
    if not cover_bytes:
        raise RuntimeError("Empty cover response from " + cover_url)

    optimized = optimize_cover(cover_bytes)
    if optimized is not None:
        cover_bytes = optimized
        relative_path = "img/last-release-cover.jpg"
    else:
        extension = guess_extension(cover_url, headers.get("content-type", ""))
        relative_path = f"img/last-release-cover{extension}"
    candidate["cover"] = relative_path

    if not dry_run:
        IMG_DIR.mkdir(parents=True, exist_ok=True)
        (ROOT / relative_path).write_bytes(cover_bytes)
    return candidate


def build_candidate(message: dict, listen_url: str, existing: dict) -> dict:
    page_bytes, _ = fetch(listen_url)
    page = page_bytes.decode("utf-8", "replace")
    meta = get_meta(page)

    raw_title = (
        meta.get("og:title")
        or meta.get("twitter:title")
        or (message["text"].splitlines()[0] if message["text"] else "")
        or existing.get("title", "")
    )
    title = clean_title(raw_title) or existing.get("title") or "Новый релиз"
    cover_source = meta.get("og:image") or meta.get("twitter:image") or ""
    description = extract_description(message["text"])

    # Keep updated_at stable for the same Telegram post. It is only used as a
    # cache-buster for the cover, and a stable value avoids creating a new PR
    # diff on every scheduled run while a PR is still waiting for approval.
    now = message.get("date") or datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "title": title,
        "description": description,
        "cover": existing.get("cover", "img/last-release-cover.jpg"),
        "cover_source_url": cover_source,
        # BandLink does not expose an mp3 preview, so automatic releases start
        # without audio; the site hides the player until audio_url is filled in.
        "audio_url": "",
        "listen_url": listen_url,
        "listen_label": existing.get("listen_label") or "ЛАДНО ПОЙДУ ПОСЛУШАЮ",
        "tracklist_url": listen_url,
        "tracklist_label": f"📀 Слушать: {title}",
        "player_title": f"YELTSIN IS ILLUMINATI - {title}",
        "extra_link_url": "",
        "extra_link_text": "",
        "source_url": message["url"],
        "source_date": message["date"],
        "updated_at": now,
    }


def same_release(existing: dict, candidate: dict) -> bool:
    if not existing:
        return False
    if any(existing.get(key) != candidate.get(key) for key in COMPARE_KEYS):
        return False
    cover = existing.get("cover")
    return bool(cover) and (ROOT / cover).is_file()


def make_branch(candidate: dict) -> str:
    key = f"{candidate.get('source_url', '')}|{candidate.get('listen_url', '')}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    return f"auto/release-{digest}"


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Detect and print the candidate without changing files.",
    )
    args = parser.parse_args()

    existing = load_json(DATA_FILE)
    messages = collect_messages()
    found = find_release(messages)
    if not found:
        print("No release candidate found in the Telegram channel.")
        set_output("changed", "false")
        return 0

    message, listen_url = found
    candidate = build_candidate(message, listen_url, existing)
    candidate = apply_cover(candidate, dry_run=args.dry_run)
    changed = not same_release(existing, candidate)

    print(f"Latest post with release link: {message['url']}")
    print(f"Listen URL: {listen_url}")
    print(f"Detected title: {candidate['title']}")
    print("Description lines:")
    for line in candidate["description"]:
        print(f"  - {line}")
    print(f"Cover: {candidate['cover']} ({candidate['cover_source_url']})")

    branch = make_branch(candidate)
    set_output("changed", "true" if changed else "false")
    set_output("branch", branch)
    set_output("title", candidate["title"])
    set_output("listen_url", candidate["listen_url"])
    set_output("source_url", candidate["source_url"])

    if not changed:
        print("Latest release is already up to date; nothing to do.")
        return 0

    if args.dry_run:
        print("DRY RUN: files were not modified.")
        print(json.dumps(candidate, ensure_ascii=False, indent=2))
        return 0

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(
        json.dumps(candidate, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Updated {DATA_FILE.relative_to(ROOT)}")
    print(f"Suggested branch: {branch}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - show a readable error in Actions logs
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
