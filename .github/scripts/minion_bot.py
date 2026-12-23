#!/usr/bin/env python3
"""Kevin the Minion Telegram bot: random phrases, minion translation and a
joke "papoyness" analyzer.

Uses only the Python standard library. By default it processes pending updates
once and exits, which is convenient for cron on shared hosting:

    python3 minion_bot.py

For a long-running bot use:

    python3 minion_bot.py --loop

The token is read from TELEGRAM_BOT_TOKEN or from --token-file. State (polling
offset + pending per-chat modes) is stored in --state, outside the web root.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

try:
    import fcntl
except ImportError:  # Windows (local development/tests)
    fcntl = None

API_BASE = "https://api.telegram.org/bot"
USER_AGENT = "minion-kevin-bot/1.0"
ALLOWED_UPDATES = ["message", "callback_query"]

# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------

PHRASES = [
    ("Bello!", "привет"),
    ("Poopaye!", "пока"),
    ("Tulaliloo ti amo!", "я люблю тебя"),
    ("Gelato!", "мороженое"),
    ("Papoy!", "папа"),
    ("Banana!", "банан"),
    ("Me want banana!", "я хочу банан"),
    ("Bee do bee do bee do!", "пожар!"),
    ("Luk at tu!", "посмотри на себя"),
    ("Whaaat?", "что?"),
    ("Kampai!", "ура, тост!"),
    ("Bapple!", "яблоко"),
    ("Miam miam!", "ням-ням"),
    ("Namu namu!", "ням-ням"),
    ("Underwear!", "трусы"),
    ("Butt!", "попа"),
    ("Okey-dokey!", "хорошо"),
    ("Tuka!", "тут"),
    ("Pwede?", "можно?"),
    ("Woo-la-la!", "вау"),
    ("Chasy!", "часы"),
    ("Bana-nana!", "бананы"),
    ("Tatata!", "та-да!"),
    ("Kuda?", "куда?"),
    ("Pina!", "ананас"),
    ("Aguacate!", "авокадо"),
    ("Dulce!", "сладкое"),
    ("Hana!", "цветок"),
    ("Blumock!", "блумок"),
    ("Bodo!", "бодо"),
    ("Loka!", "локо"),
    ("To si si!", "то си си"),
    ("Banana split?", "банановый сплит?"),
    ("Me want gelato!", "я хочу мороженое"),
    ("No no no!", "нет-нет-нет"),
    ("Yay!", "ура"),
    ("Mumu!", "му-му"),
    ("Biba!", "биба"),
    ("Papoy papoy!", "папа-папа"),
    ("Banana banana!", "банан-банан"),
]

# Russian/English word -> variants of minion speech.
WORDS = {
    "привет": ["bello"],
    "здравствуй": ["bello"],
    "здарова": ["bello"],
    "хай": ["bello"],
    "hello": ["bello"],
    "hi": ["bello"],
    "пока": ["poopaye"],
    "прощай": ["poopaye"],
    "bye": ["poopaye"],
    "спасибо": ["tank yu"],
    "благодарю": ["tank yu"],
    "thanks": ["tank yu"],
    "пожалуйста": ["pliz"],
    "please": ["pliz"],
    "да": ["da"],
    "ага": ["da"],
    "yes": ["da"],
    "нет": ["no", "nyet"],
    "не": ["no"],
    "no": ["no"],
    "я": ["me"],
    "меня": ["me"],
    "мне": ["me"],
    "мной": ["me"],
    "ты": ["tu"],
    "тебя": ["tu"],
    "тебе": ["tu"],
    "тобой": ["tu"],
    "мы": ["we"],
    "нас": ["we"],
    "вы": ["tu"],
    "они": ["dey"],
    "люблю": ["ti amo", "amour"],
    "любить": ["ti amo"],
    "любит": ["ti amo"],
    "love": ["ti amo"],
    "хочу": ["want"],
    "хочет": ["want"],
    "хотим": ["want"],
    "want": ["want"],
    "банан": ["banana"],
    "бананы": ["bananas"],
    "бананов": ["bananas"],
    "banana": ["banana"],
    "bananas": ["bananas"],
    "папа": ["papoy"],
    "папой": ["papoy"],
    "папе": ["papoy"],
    "отец": ["papoy"],
    "papa": ["papoy"],
    "father": ["papoy"],
    "мама": ["mama"],
    "мамой": ["mama"],
    "mama": ["mama"],
    "миньон": ["minion"],
    "миньоны": ["minions"],
    "minion": ["minion"],
    "друг": ["amigo"],
    "друзья": ["amigos"],
    "другу": ["amigo"],
    "friend": ["amigo"],
    "хорошо": ["okey-dokey"],
    "ок": ["okey-dokey"],
    "окей": ["okey-dokey"],
    "ok": ["okey-dokey"],
    "okay": ["okey-dokey"],
    "что": ["wha"],
    "what": ["wha"],
    "как": ["how"],
    "дела": ["doing"],
    "мороженое": ["gelato"],
    "мороженка": ["gelato"],
    "gelato": ["gelato"],
    "огонь": ["bee do bee do"],
    "пожар": ["bee do bee do"],
    "fire": ["bee do bee do"],
    "ем": ["omnom"],
    "есть": ["omnom"],
    "ням": ["miam miam"],
    "иду": ["go"],
    "идти": ["go"],
    "пойдем": ["go"],
    "go": ["go"],
    "sleep": ["sleepy"],
    "смотреть": ["luk"],
    "посмотри": ["luk"],
    "look": ["luk"],
    "тут": ["tuka"],
    "здесь": ["tuka"],
    "там": ["dere"],
    "there": ["dere"],
    "можно": ["pwede"],
    "ура": ["kampai"],
    "класс": ["kampai"],
    "круто": ["kampai"],
    "попа": ["butt"],
    "попка": ["butt"],
    "трусы": ["underwear"],
    "butt": ["butt"],
    "яблоко": ["bapple"],
    "яблоки": ["bapples"],
    "цветок": ["hana"],
    "цветы": ["hana"],
    "сладкий": ["dulce"],
    "сладко": ["dulce"],
    "авокадо": ["aguacate"],
    "ананас": ["pina"],
    "танец": ["dance"],
    "dance": ["dance"],
    "работать": ["work"],
    "work": ["work"],
    "money": ["money"],
    "малыш": ["bambino"],
    "ребенок": ["bambino"],
    "дети": ["bambinos"],
    "это": ["dis"],
    "этот": ["dis"],
    "this": ["dis"],
    "пицца": ["pizza"],
    "кофе": ["coffe"],
    "сок": ["juice"],
    "танцы": ["dance"],
    "любовь": ["amour"],
    "сердце": ["amour"],
    "хороший": ["goodo"],
    "плохой": ["bado"],
    "большой": ["biggo"],
    "маленький": ["smallo"],
    "быстро": ["zoom-zoom"],
    "тихо": ["shhh"],
    "иди": ["go"],
    "иди сюда": ["come tu"],
    "давай": ["lets go"],
    "подожди": ["waito"],
    "сейчас": ["nowa"],
    "завтра": ["tomorrowa"],
    "сегодня": ["todaya"],
    "всегда": ["alwaysa"],
    "никогда": ["never"],
    "почему": ["whya"],
    "потому": ["because-a"],
    "где": ["where-a"],
    "куда": ["kuda"],
    "откуда": ["otkuda"],
    "кто": ["who-a"],
    "когда": ["when-a"],
    "сколько": ["how mucha"],
    "деньги": ["money"],
    "дом": ["home-o"],
    "домой": ["home-o"],
    "работа": ["work-o"],
    "школа": ["schoolo"],
    "универ": ["univer-o"],
    "интернет": ["interneto"],
    "телефон": ["telephono"],
    "компьютер": ["komputer"],
    "игра": ["game-o"],
    "играть": ["play-o"],
    "гулять": ["walk-o"],
    "спать": ["sleepo"],
    "кушать": ["omnom"],
    "пить": ["drinko"],
    "вода": ["watero"],
    "чай": ["tea-o"],
    "молоко": ["milk-o"],
    "хлеб": ["bread-o"],
    "сыр": ["cheese-o"],
    "мясо": ["meat-o"],
    "рыба": ["fish-o"],
    "суп": ["soup-o"],
    "каша": ["porridge-o"],
    "сахар": ["sugar-o"],
    "соль": ["salt-o"],
    "перец": ["pepper-o"],
    "огурец": ["cucumber-o"],
    "помидор": ["tomato-o"],
    "картошка": ["potato-o"],
    "картофель": ["potato-o"],
    "лук": ["onion-o"],
    "чеснок": ["garlic-o"],
    "арбуз": ["watermelon-o"],
    "дыня": ["melon-o"],
    "виноград": ["grapes-o"],
    "апельсин": ["orange-o"],
    "мандарин": ["mandarin-o"],
    "лимон": ["lemon-o"],
    "клубника": ["strawberry-o"],
    "малина": ["raspberry-o"],
    "шоколад": ["chocolate-o"],
    "конфета": ["candy-o"],
    "торт": ["cake-o"],
    "печенье": ["cookie-o"],
    "кошка": ["cat-o"],
    "кот": ["cat-o"],
    "собака": ["dog-o"],
    "пес": ["dog-o"],
    "птица": ["bird-o"],
    "рыбка": ["fish-o"],
    "мышка": ["mouse-o"],
    "слон": ["elephant-o"],
    "тигр": ["tiger-o"],
    "лев": ["lion-o"],
    "обезьяна": ["monkey-o"],
    "медведь": ["bear-o"],
    "заяц": ["hare-o"],
    "кролик": ["rabbit-o"],
    "машина": ["car-o"],
    "автобус": ["bus-o"],
    "поезд": ["train-o"],
    "самолет": ["plane-o"],
    "корабль": ["ship-o"],
    "велосипед": ["bike-o"],
    "улица": ["street-o"],
    "город": ["city-o"],
    "страна": ["country-o"],
    "мир": ["world-o"],
    "солнце": ["sun-o"],
    "луна": ["moon-o"],
    "звезда": ["star-o"],
    "небо": ["sky-o"],
    "море": ["sea-o"],
    "река": ["river-o"],
    "лес": ["forest-o"],
    "гора": ["mountain-o"],
    "дождь": ["rain-o"],
    "снег": ["snow-o"],
    "ветер": ["wind-o"],
    "холодно": ["cold-o"],
    "жарко": ["hot-o"],
    "смешно": ["funny-o"],
    "грустно": ["sad-o"],
    "страшно": ["scary-o"],
    "интересно": ["interesting-o"],
    "скучно": ["boring-o"],
    "красиво": ["beautiful-o"],
    "вкусно": ["tasty-o"],
    "много": ["mucho"],
    "мало": ["poco"],
    "очень": ["very-a"],
    "совсем": ["totally-a"],
    "немного": ["little-a"],
    "всё": ["alla"],
    "все": ["alla"],
    "ничего": ["nada"],
    "ничего себе": ["wow-a"],
    "ой": ["oy"],
    "ай": ["ay"],
    "вау": ["wow"],
    "wow": ["wow"],
    "супер": ["super-o"],
    "ужас": ["uyas"],
    "кошмар": ["koshmar-o"],
    "победа": ["victory-o"],
    "праздник": ["party-o"],
    "подарок": ["present-o"],
    "сюрприз": ["surprise-o"],
    "мяч": ["ball-o"],
    "игрушка": ["toy-o"],
    "книга": ["book-o"],
    "читать": ["read-o"],
    "писать": ["write-o"],
    "рисовать": ["draw-o"],
    "петь": ["sing-o"],
    "слушать": ["listen-o"],
    "музыка": ["musico"],
    "песня": ["song-o"],
    "концерт": ["concert-o"],
    "гитара": ["guitar-o"],
    "барабан": ["drum-o"],
    "пианино": ["piano-o"],
    "танцевать": ["dance-o"],
    "прыгать": ["jump-o"],
    "бегать": ["run-o"],
    "плавать": ["swim-o"],
    "летать": ["fly-o"],
    "смеяться": ["laugh-o"],
    "плакать": ["cry-o"],
    "просыпаться": ["wake-o"],
    "умываться": ["wash-o"],
    "одеваться": ["dress-o"],
    "купаться": ["bathe-o"],
    "бриться": ["shave-o"],
    "готовить": ["cook-o"],
    "убирать": ["clean-o"],
    "помогать": ["help-o"],
    "дружить": ["friend-o"],
    "целовать": ["kiss-o"],
    "обнимать": ["hug-o"],
    "ждать": ["wait-o"],
    "искать": ["search-o"],
    "найти": ["find-o"],
    "терять": ["lost-o"],
    "давать": ["give-o"],
    "брать": ["take-o"],
    "покупать": ["buy-o"],
    "продавать": ["sell-o"],
    "платить": ["pay-o"],
    "открывать": ["open-o"],
    "закрывать": ["close-o"],
    "включать": ["on-o"],
    "выключать": ["off-o"],
    "нажимать": ["press-o"],
    "нажать": ["press-o"],
    "нажал": ["pressed-o"],
    "нажала": ["pressed-o"],
    "кнопка": ["button-o"],
    "код": ["code-o"],
    "сайт": ["site-o"],
    "файл": ["file-o"],
    "папка": ["folder-o"],
    "гит": ["git-o"],
    "сервер": ["server-o"],
    "деплой": ["deploy-o"],
    "бот": ["bot-o"],
    "телеграм": ["telegram-o"],
    "телеграмм": ["telegram-o"],
    "сообщение": ["message-o"],
    "текст": ["text-o"],
    "слово": ["word-o"],
    "буква": ["letter-o"],
    "язык": ["language-o"],
    "перевод": ["translate-o"],
    "миньонский": ["minion-o"],
    "папойность": ["papoyness-o"],
    "анализатор": ["analyzer-o"],
    "анализ": ["analysis-o"],
    "бананчик": ["bananito"],
    "банановый": ["banana-o"],
    "банановая": ["banana-o"],
    "банановое": ["banana-o"],
}

CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

WORD_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё]+|[^A-Za-zА-Яа-яЁё]+")
ONLY_WORD_RE = re.compile(r"^[A-Za-zА-Яа-яЁё]+$")
CYR_RE = re.compile(r"[А-Яа-яЁё]")

PAPOY_SIGNS = [
    (("пап", "papoy", "papa", "father", "отец"), 25, "папа/папой"),
    (("банан", "banana"), 20, "банан"),
    (("миньон", "minion"), 15, "миньон"),
    (("очк", "goggle"), 10, "очки"),
    (("комбинезон", "джинс", "overall"), 8, "комбинезон"),
    (("любл", "love", "amour", "ti amo"), 8, "любовь"),
    (("белло", "bello"), 7, "bello"),
    (("тулалилу", "tulaliloo"), 12, "тулалилу"),
    (("попа", "butt", "bottom"), 6, "попа"),
    (("мороженое", "gelato"), 5, "мороженое"),
    (("🍌",), 18, "🍌"),
]


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def format_user(user: dict) -> str:
    user = user or {}
    parts = [f"id={user.get('id', '?')}"]
    username = user.get("username")
    if username:
        parts.append(f"@{username}")
    name = " ".join(
        part for part in (user.get("first_name"), user.get("last_name")) if part
    )
    if name:
        parts.append(json.dumps(name, ensure_ascii=False))
    return " ".join(parts)


def log_event(
    direction: str,
    chat_id=None,
    user: Optional[dict] = None,
    text: Optional[str] = None,
    data: Optional[str] = None,
    note: Optional[str] = None,
) -> None:
    """Write one conversation line to stdout (worker redirects it to minion_bot.log).

    Token and other secrets are never passed here.
    """
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parts = [timestamp, f"[{direction}]"]
    if chat_id is not None:
        parts.append(f"chat={chat_id}")
    if user:
        parts.append(f"user=({format_user(user)})")
    if data is not None:
        parts.append(f"data={json.dumps(data, ensure_ascii=False)}")
    if text is not None:
        parts.append(f"text={json.dumps(text, ensure_ascii=False)}")
    if note:
        parts.append(f"note={json.dumps(note, ensure_ascii=False)}")
    print(" ".join(parts), flush=True)


def describe_non_text_message(message: dict) -> str:
    for kind in (
        "sticker", "photo", "voice", "audio", "video", "video_note",
        "document", "animation", "contact", "location", "poll", "dice",
    ):
        if kind in message:
            return f"<{kind}>"
    return "<non-text>"


# ---------------------------------------------------------------------------
# Telegram API
# ---------------------------------------------------------------------------

def api_call(token: str, method: str, params: dict, timeout: int = 30):
    started = time.monotonic()
    url = f"{API_BASE}{token}/{method}"
    data = json.dumps(params, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"Telegram {method} HTTP {exc.code}: {detail}") from exc
    elapsed = time.monotonic() - started
    if method != "getUpdates" and elapsed > 2.0:
        print(
            f"WARNING: Telegram {method} took {elapsed:.1f}s",
            file=sys.stderr,
            flush=True,
        )
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {payload}")
    return payload.get("result")


def send_message(token: str, chat_id, text: str, reply_markup: Optional[dict] = None) -> None:
    params = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        params["reply_markup"] = reply_markup
    api_call(token, "sendMessage", params, timeout=25)
    log_event("OUT", chat_id=chat_id, text=text, note="keyboard" if reply_markup else None)


def answer_callback(token: str, callback_id: str, text: str = "") -> None:
    params = {"callback_query_id": callback_id}
    if text:
        params["text"] = text
    try:
        api_call(token, "answerCallbackQuery", params, timeout=15)
    except Exception as exc:  # noqa: BLE001
        # A stale callback must not abort the reply: sending the prompt/text is
        # more important than the little toast notification in Telegram.
        print(f"WARNING: answerCallbackQuery failed: {exc}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

def load_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    state.setdefault("offset", 0)
    pending = state.get("pending")
    if not isinstance(pending, dict):
        pending = {}
    state["pending"] = {str(k): str(v) for k, v in pending.items() if v}
    return state


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def get_pending(state: dict, chat_id) -> Optional[str]:
    return state.get("pending", {}).get(str(chat_id))


def set_pending(state: dict, chat_id, mode: Optional[str]) -> None:
    pending = state.setdefault("pending", {})
    if mode:
        pending[str(chat_id)] = mode
    else:
        pending.pop(str(chat_id), None)


# ---------------------------------------------------------------------------
# Minion text features
# ---------------------------------------------------------------------------

def random_phrase() -> str:
    phrase, meaning = random.choice(PHRASES)
    return f"🎲 <b>{html.escape(phrase)}</b>\n<i>{html.escape(meaning)}</i>"


def normalize_key(word: str) -> str:
    return word.lower().replace("ё", "е")


def transliterate_cyrillic(word: str) -> str:
    output = []
    for char in word.lower():
        output.append(CYR_TO_LAT.get(char, char))
    result = "".join(output)
    if word.isupper() and len(word) > 1:
        return result.upper()
    if word[:1].isupper():
        return result[:1].upper() + result[1:]
    return result


def match_case(original: str, replacement: str) -> str:
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement[:1].lower() + replacement[1:]


def minionify_unknown(word: str) -> str:
    base = transliterate_cyrillic(word) if CYR_RE.search(word) else word
    if len(base) <= 2:
        return base
    result = base
    low = result.lower()
    if low[-1] not in "aeiouy":
        result += random.choice(["o", "a", "u", "oo"])
    elif random.random() < 0.35:
        result += random.choice(["po", "ka", "na", "bo", "la"])
    return match_case(word, result)


def translate_to_minion(text: str) -> str:
    parts = WORD_TOKEN_RE.findall(text.strip())
    output = []
    for part in parts:
        if ONLY_WORD_RE.match(part):
            variants = WORDS.get(normalize_key(part))
            if variants:
                output.append(match_case(part, random.choice(variants)))
            else:
                output.append(minionify_unknown(part))
        else:
            output.append(part)
    result = re.sub(r"[ \t]+", " ", "".join(output)).strip()
    if not result:
        return "Bello! Banana?"

    if random.random() < 0.55:
        result = random.choice(
            ["Bello!", "Banana!", "Wha?", "Papoy!", "Tulaliloo!", "Bee do bee do!"]
        ) + " " + result
    if random.random() < 0.25:
        result = result.rstrip(" .!?") + " " + random.choice(
            ["Banana!", "Poopaye!", "Gelato!", "Papoy!"]
        )
    return result


def papoy_score(text: str) -> tuple[int, list[str], str]:
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    score = 18 + int(digest[:8], 16) % 40  # stable 18..57 base
    signs: list[str] = []

    for keywords, bonus, label in PAPOY_SIGNS:
        if any(keyword in normalized for keyword in keywords):
            score += bonus
            signs.append(label)

    letters = [char for char in text if char.isalpha()]
    if len(letters) >= 5 and sum(char.isupper() for char in letters) / len(letters) > 0.7:
        score += 8
        signs.append("КАПС")
    exclamations = min(8, text.count("!") * 2)
    if exclamations:
        score += exclamations
        signs.append("восклицания")
    if len(normalized) > 60:
        score += 5
        signs.append("длинный текст")

    score = max(0, min(100, int(score)))
    if score >= 85:
        verdict = "🍌👑 АБСОЛЮТНЫЙ ПАПОЙ! Кевин в восторге!"
    elif score >= 65:
        verdict = "🍌 Высокая папойность. Почти готов(а) командовать миньонами."
    elif score >= 45:
        verdict = "🙂 Средняя папойность. Что-то миньонское в тебе есть."
    elif score >= 25:
        verdict = "🤏 Низковатая папойность. Добавь бананов."
    else:
        verdict = "🚫 Почти нулевая папойность. Ты не миньон, но это поправимо."
    return score, signs, verdict


def analyze_papoy(text: str) -> str:
    excerpt = text.strip()
    if len(excerpt) > 200:
        excerpt = excerpt[:197].rstrip() + "…"
    score, signs, verdict = papoy_score(excerpt)
    bar = "█" * (score // 10) + "░" * (10 - score // 10)
    result = (
        "🍌 <b>Анализатор папойности</b>\n\n"
        f"«{html.escape(excerpt)}»\n\n"
        f"<b>Папойность: {score}%</b>\n"
        f"<code>{bar}</code>\n\n"
        f"{html.escape(verdict)}"
    )
    if signs:
        result += f"\n\n<i>Признаки: {html.escape(', '.join(signs))}</i>"
    return result


def format_translation(text: str) -> str:
    source = text.strip()
    if len(source) > 1000:
        source = source[:1000].rstrip() + "…"
    translated = translate_to_minion(source)
    return (
        "🍌 <b>Перевод на миньонский:</b>\n\n"
        f"<i>{html.escape(source)}</i>\n\n"
        f"<b>{html.escape(translated)}</b>"
    )


# ---------------------------------------------------------------------------
# Bot logic
# ---------------------------------------------------------------------------

def menu_keyboard(cancel: bool = False) -> dict:
    rows = [
        [
            {"text": "🎲 Случайная фраза", "callback_data": "random"},
            {"text": "🔄 На миньонский", "callback_data": "minion"},
        ],
        [{"text": "🍌 Анализатор папойности", "callback_data": "papoy"}],
    ]
    if cancel:
        rows[1].append({"text": "❌ Отмена", "callback_data": "cancel"})
    return {"inline_keyboard": rows}


HELP_TEXT = (
    "Bello! 🍌 Me Kevin, minion bot.\n\n"
    "Что умею:\n"
    "🎲 /random — случайная миньонская фраза\n"
    "🔄 /minion текст — перевести на миньонский\n"
    "🍌 /papoy текст — измерить папойность\n\n"
    "Или жми кнопки ниже. Просто напиши что-нибудь — отвечу как миньон!"
)


def parse_command(text: str) -> tuple[Optional[str], str]:
    if not text.startswith("/"):
        return None, ""
    parts = text.split(None, 1)
    command = parts[0].split("@", 1)[0].lower()
    argument = parts[1].strip() if len(parts) > 1 else ""
    return command, argument


def handle_message(token: str, state: dict, message: dict) -> None:
    sender = message.get("from") or {}
    if sender.get("is_bot"):
        return
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        chat_id = sender.get("id")
    if chat_id is None:
        return

    raw_text = message.get("text")
    caption = message.get("caption")
    if raw_text is not None:
        log_event("IN", chat_id=chat_id, user=sender, text=raw_text)
    elif caption is not None:
        log_event(
            "IN", chat_id=chat_id, user=sender, text=caption,
            note=describe_non_text_message(message),
        )
    else:
        log_event(
            "IN", chat_id=chat_id, user=sender,
            note=describe_non_text_message(message),
        )

    text = (raw_text or caption or "").strip()
    command, argument = parse_command(text)

    if command in ("/start", "/help", "/menu"):
        set_pending(state, chat_id, None)
        send_message(token, chat_id, HELP_TEXT, menu_keyboard())
        return

    if command in ("/cancel",):
        set_pending(state, chat_id, None)
        send_message(token, chat_id, "Ладно, отменил. Bello!", menu_keyboard())
        return

    if command in ("/random", "/phrase", "/minion_phrase"):
        set_pending(state, chat_id, None)
        send_message(token, chat_id, random_phrase(), menu_keyboard())
        return

    if command == "/minion":
        if argument:
            set_pending(state, chat_id, None)
            send_message(token, chat_id, format_translation(argument), menu_keyboard())
        else:
            set_pending(state, chat_id, "minion")
            send_message(
                token,
                chat_id,
                "🍌 Пришли текст, который надо перевести на миньонский.",
                menu_keyboard(cancel=True),
            )
        return

    if command == "/papoy":
        if argument:
            set_pending(state, chat_id, None)
            send_message(token, chat_id, analyze_papoy(argument), menu_keyboard())
        else:
            set_pending(state, chat_id, "papoy")
            send_message(
                token,
                chat_id,
                "🍌 Пришли текст для анализа папойности.",
                menu_keyboard(cancel=True),
            )
        return

    if command:
        set_pending(state, chat_id, None)
        send_message(token, chat_id, "Не знаю такой команды. " + HELP_TEXT, menu_keyboard())
        return

    pending = get_pending(state, chat_id)
    if pending == "minion" and text:
        set_pending(state, chat_id, None)
        send_message(token, chat_id, format_translation(text), menu_keyboard())
        return
    if pending == "papoy" and text:
        set_pending(state, chat_id, None)
        send_message(token, chat_id, analyze_papoy(text), menu_keyboard())
        return

    # Default: any message gets a random Minion phrase with action buttons.
    send_message(token, chat_id, random_phrase(), menu_keyboard())


def handle_callback(token: str, state: dict, callback: dict) -> None:
    callback_id = callback.get("id", "")
    data = callback.get("data", "")
    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    sender = callback.get("from") or {}
    chat_id = chat.get("id", sender.get("id"))
    if chat_id is None:
        return

    log_event("CALLBACK", chat_id=chat_id, user=sender, data=data)

    if data == "random":
        answer_callback(token, callback_id, "Bello!")
        send_message(token, chat_id, random_phrase(), menu_keyboard())
    elif data == "minion":
        set_pending(state, chat_id, "minion")
        answer_callback(token, callback_id, "Пришли текст сообщением")
        send_message(
            token,
            chat_id,
            "🍌 Пришли текст, который надо перевести на миньонский.",
            menu_keyboard(cancel=True),
        )
    elif data == "papoy":
        set_pending(state, chat_id, "papoy")
        answer_callback(token, callback_id, "Пришли текст сообщением")
        send_message(
            token,
            chat_id,
            "🍌 Пришли текст для анализа папойности.",
            menu_keyboard(cancel=True),
        )
    elif data == "cancel":
        set_pending(state, chat_id, None)
        answer_callback(token, callback_id, "Отменено")
        send_message(token, chat_id, "Ладно, отменил. Bello!", menu_keyboard())
    else:
        answer_callback(token, callback_id, "")


def process_updates(token: str, state: dict, state_path: Path, updates: list[dict]) -> int:
    processed = 0
    for update in updates:
        update_id = update.get("update_id")
        if update_id is None:
            continue
        try:
            if "message" in update:
                handle_message(token, state, update["message"])
            elif "callback_query" in update:
                handle_callback(token, state, update["callback_query"])
        except Exception as exc:  # noqa: BLE001 - keep processing other updates
            print(f"Update {update_id} failed: {exc}", file=sys.stderr)
        finally:
            if isinstance(update_id, int):
                state["offset"] = max(int(state.get("offset", 0)), update_id + 1)
            save_state(state_path, state)
            processed += 1
    return processed


def get_updates(token: str, offset: int, poll_timeout: int = 0) -> list[dict]:
    params = {
        "offset": offset,
        "limit": 100,
        "timeout": poll_timeout,
        "allowed_updates": ALLOWED_UPDATES,
    }
    # For long polling the HTTP timeout must exceed Telegram's poll timeout.
    result = api_call(token, "getUpdates", params, timeout=max(25, poll_timeout + 10))
    return result or []


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def read_token(token_file: Optional[Path]) -> str:
    env_token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if env_token:
        return env_token
    if token_file and token_file.is_file():
        raw = token_file.read_text(encoding="utf-8").strip()
        for line in raw.splitlines():
            line = line.strip()
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip().strip("\"'")
        return raw
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loop", action="store_true", help="Run continuously with long polling")
    parser.add_argument("--poll-timeout", type=int, default=5, help="Long-poll timeout seconds")
    parser.add_argument(
        "--state",
        default=str(Path.home() / "minion_bot_state.json"),
        help="Path to the state JSON file (keep outside the web root)",
    )
    parser.add_argument(
        "--token-file",
        default=str(Path.home() / "minion_bot_token"),
        help="File containing the bot token or TELEGRAM_BOT_TOKEN=...",
    )
    args = parser.parse_args()

    token = read_token(Path(args.token_file).expanduser())
    if not token:
        print(
            "ERROR: bot token not found. Set TELEGRAM_BOT_TOKEN or put the token into "
            f"{args.token_file}",
            file=sys.stderr,
        )
        return 2

    state_path = Path(args.state).expanduser()
    state = load_state(state_path)

    if not args.loop:
        updates = get_updates(token, int(state["offset"]), poll_timeout=0)
        processed = process_updates(token, state, state_path, updates)
        if processed:
            print(f"Processed {processed} update(s); offset={state['offset']}")
        return 0

    # Only one long-polling process may use the token: two pollers duplicate and
    # delay each other's updates. The lock is held until this process exits.
    lock_handle = None
    if fcntl is not None:
        lock_path = state_path.with_name(state_path.name + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_handle = open(lock_path, "w", encoding="utf-8")
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print(
                "ERROR: another minion_bot --loop is already running. Exiting.",
                file=sys.stderr,
                flush=True,
            )
            return 1
        lock_handle.write(str(os.getpid()) + "\n")
        lock_handle.flush()

    print("Kevin the Minion bot is polling Telegram. Press Ctrl+C to stop.", flush=True)
    while True:
        try:
            updates = get_updates(token, int(state["offset"]), poll_timeout=args.poll_timeout)
            if updates:
                processed = process_updates(token, state, state_path, updates)
                print(f"Processed {processed} update(s); offset={state['offset']}", flush=True)
        except KeyboardInterrupt:
            print("Stopped.", flush=True)
            return 0
        except Exception as exc:  # noqa: BLE001 - keep polling after network errors
            print(f"Polling error: {exc}", file=sys.stderr, flush=True)
            time.sleep(3)


if __name__ == "__main__":
    raise SystemExit(main())
