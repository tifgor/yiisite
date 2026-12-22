# Автообновление последнего релиза

Схема:

1. GitHub Actions раз в 6 часов запускает `.github/scripts/update_release.py`.
2. Скрипт читает публичную страницу `t.me/s/yeltsinisilluminati`, находит самый свежий пост со ссылкой на релиз (`band.link`, `music.yandex.*`, Spotify, Bandcamp), забирает название и обложку и обновляет `data/release.json`.
3. Если релиз изменился, workflow создаёт ветку `auto/release-<hash>` и PR в `main`.
4. В Telegram приходит сообщение от бота с обложкой, названием, ссылкой «Слушать» и кнопкой **«✅ Проверить и подтвердить»**, ведущей на этот PR.
5. Подтверждение = **Merge pull request** в GitHub (можно с телефона через GitHub mobile/app). Если скрипт ошибся — просто закрой PR без мержа; этот релиз больше не будет предлагаться.
6. После мержа серверный cron на reg.ru (раз в 5 минут) делает `git pull` + `rsync`, и сайт обновляется.
7. `script.js` читает `data/release.json` и подставляет заголовок, обложку, описание, ссылки и (если указан `audio_url`) аудио. Если `audio_url` пустой, плеер скрывается, чтобы не играл старый `preview.mp3`.

## Что настроить один раз

### 1. Telegram-бот

1. Напиши `@BotFather` → `/newbot` → получи токен вида `123456:ABC...`.
2. Напиши своему боту любое сообщение (или добавь его в свой канал/чат).
3. Узнай `chat_id`: открой `https://api.telegram.org/bot<ТОКЕН>/getUpdates` и найди `message.chat.id` (у личных сообщений это число, у каналов/групп — отрицательное число вида `-100...`). Либо напиши `@userinfobot`.
4. Проверь отправку:
   `https://api.telegram.org/bot<ТОКЕН>/sendMessage?chat_id=<CHAT_ID>&text=test`

### 2. Секреты GitHub

В репозитории: **Settings → Secrets and variables → Actions → New repository secret**:

- `TELEGRAM_BOT_TOKEN` — токен от BotFather;
- `TELEGRAM_CHAT_ID` — id чата/канала.

Если секретов нет, workflow всё равно создаст PR, просто не отправит уведомление.

### 3. Права GitHub Actions

**Settings → Actions → General → Workflow permissions**:

- включи **Read and write permissions** (или оставь управление через `permissions:` в workflow);
- включи **Allow GitHub Actions to create and approve pull requests** — без этого шаг `gh pr create` упадёт с ошибкой.

### 4. Проверка

- **Actions → Update latest release → Run workflow** — ручной запуск (по умолчанию без `force`).
- Локально: `python .github/scripts/update_release.py --dry-run` — только показать, что скрипт нашёл, ничего не меняя.

## Поведение и нюансы

- Пока открыт PR по релизу, повторные запуски не спамят в Telegram и не создают новый PR.
- Закрытый без мержа PR запоминается: этот же релиз не будет предлагаться снова. Если нужно вернуть — запусти workflow вручную с `force=true` (или удали/переоткрой PR).
- `preview.mp3` из BandLink автоматически не скачать. Для нового релиза плеер будет скрыт; если захочешь аудио, положи файл в репозиторий и укажи путь в `data/release.json` в поле `audio_url` (можно прямо в PR или отдельным коммитом).
- Статичная разметка в `index.html` остаётся запасным вариантом, если `data/release.json` недоступен.
- Если захочешь подтверждение прямо inline-кнопками «✅ / ❌» в Telegram (без перехода в GitHub), понадобится маленький постоянно работающий обработчик webhook (Cloudflare Worker / VPS) с GitHub-токеном — это отдельный шаг, текущая схема работает без сервера.
