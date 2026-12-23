# Kevin the Minion bot

Бот на Python (только стандартная библиотека) отвечает в Telegram на сообщения:

- случайная миньонская фраза с переводом (`/random`, или любое сообщение без команды);
- перевод текста на «миньонский» (`/minion текст` или кнопка «🔄 На миньонский»);
- шуточный анализатор папойности от 0 до 100% (`/papoy текст` или кнопка «🍌 Анализатор папойности»).

Под сообщениями есть inline-кнопки меню. У режимов перевода/анализа есть кнопка отмены.

## Как работает

`minion_bot.py` вызывает Telegram `getUpdates` и отвечает на новые сообщения. По умолчанию он делает один проход и выходит — это удобно для cron на reg.ru:

```cron
* * * * * python3 .../minion_bot.py ...
```

То есть ответ приходит в течение примерно минуты. Offset и ожидающие режимы хранятся в JSON-файле состояния вне web-root. Для мгновенных ответов можно запустить `python3 minion_bot.py --loop` на машине/сервере, где процесс может работать постоянно.

Важно: Telegram не даёт ботам писать первым. Пользователь должен сам написать боту или нажать Start.

## Настройка на reg.ru

Токен — тот же, что в `TELEGRAM_BOT_TOKEN` в GitHub Secrets (или новый из BotFather). Не коммить его в репозиторий и не клади в `~/www/...`.

### 1. Обновить репозиторий на сервере

```bash
cd ~/yiisite-repo && git pull --ff-only
```

### 2. Создать файл с токеном

```bash
read -rsp 'Bot token: ' TG_TOKEN; echo; printf '%s\n' "$TG_TOKEN" > ~/minion_bot_token; chmod 600 ~/minion_bot_token; unset TG_TOKEN
```

(вставь токен и нажми Enter; символы при вводе не отображаются).

### 3. Проверить вручную

```bash
python3 --version
python3 ~/yiisite-repo/.github/scripts/minion_bot.py --token-file ~/minion_bot_token --state ~/minion_bot_state.json
```

Напиши боту `/start` и запусти команду ещё раз — должен прийти ответ. Если `python3` не найден, проверь `python --version` и замени команду в cron.

### 4. Добавить cron (раз в минуту)

Сначала посмотри, что уже есть, чтобы не дублировать:

```bash
crontab -l
```

Если строки с `minion_bot.py` ещё нет:

```bash
(crontab -l 2>/dev/null; echo '* * * * * /usr/bin/python3 /var/www/u3436763/data/yiisite-repo/.github/scripts/minion_bot.py --token-file /var/www/u3436763/data/minion_bot_token --state /var/www/u3436763/data/minion_bot_state.json >> /var/www/u3436763/data/minion_bot.log 2>&1') | crontab -
```

Проверка:

```bash
crontab -l
tail -n 20 ~/minion_bot.log
```

### Остановить

Убрать строку с `minion_bot.py` из `crontab -e`.

## Тесты

```bash
python3 -m unittest discover -s .github/scripts -p 'test_minion_bot.py' -v
```
