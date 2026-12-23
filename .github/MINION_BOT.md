# Kevin the Minion bot

Бот на Python (только стандартная библиотека) отвечает в Telegram на сообщения:

- случайная миньонская фраза с переводом (`/random`, или любое сообщение без команды);
- перевод текста на «миньонский» (`/minion текст` или кнопка «🔄 На миньонский»);
- шуточный анализатор папойности от 0 до 100% (`/papoy текст` или кнопка «🍌 Анализатор папойности»).

Под сообщениями есть inline-кнопки меню. У режимов перевода/анализа есть кнопка отмены.

## Как работает

`minion_bot.py --loop` работает через Telegram long polling: один процесс постоянно ждёт новые сообщения и отвечает почти мгновенно. Cron нужен только как watchdog — раз в минуту проверяет, что процесс жив, и перезапускает его, если хостинг его убил:

```cron
* * * * * /bin/bash /path/to/minion_bot_worker.sh >> /path/to/minion_bot_worker.log 2>&1
```

Это легче для сервера, чем отдельный polling каждые 10 секунд: одно соединение и один Python-процесс, watchdog обычно просто видит, что процесс уже работает, и сразу выходит.

Offset и ожидающие режимы хранятся в JSON-файле состояния вне web-root. Важно не запускать одновременно старую cron-строку с `minion_bot.py` (один проход) и новый loop-процесс: они будут мешать друг другу через `getUpdates`.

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

Напиши боту `/start` и запусти команду ещё раз — должен прийти ответ. Нужен Python 3.7+; watchdog сам выбирает подходящий интерпретатор (например `/usr/bin/python3.12`) и проверяет наличие `ssl`/`urllib`. Если ни один не подошёл, можно задать вручную: `MINION_BOT_PYTHON=/путь/к/python3.12`.

### 4. Заменить cron на loop + watchdog

Сначала посмотри, что уже есть:

```bash
crontab -l
```

Команда ниже убирает старую строку с `minion_bot.py` (одноразовый запуск) и добавляет строку с `minion_bot_worker.sh`:

```bash
(crontab -l 2>/dev/null | grep -v 'minion_bot.py'; echo '* * * * * /bin/bash /var/www/u3436763/data/yiisite-repo/.github/scripts/minion_bot_worker.sh >> /var/www/u3436763/data/minion_bot_worker.log 2>&1') | crontab -
```

Запустить сразу, не дожидаясь cron:

```bash
bash ~/yiisite-repo/.github/scripts/minion_bot_worker.sh restart
```

Проверка:

```bash
crontab -l
bash ~/yiisite-repo/.github/scripts/minion_bot_worker.sh status
tail -n 20 ~/minion_bot.log
```

После этого ответы должны приходить почти сразу.

### Остановить / перезапустить

```bash
bash ~/yiisite-repo/.github/scripts/minion_bot_worker.sh stop
bash ~/yiisite-repo/.github/scripts/minion_bot_worker.sh restart
```

Полностью отключить — убрать строку с `minion_bot_worker.sh` из `crontab -e` и выполнить `stop`.

## Логи переписки

Все входящие сообщения, нажатия кнопок и ответы бота пишутся в `~/minion_bot.log` (файл вне web-root). Формат — одна строка на событие:

```text
2026-12-23T20:42:08Z [IN] chat=42 user=(id=42 @username "Имя") text="/minion привет"
2026-12-23T20:42:08Z [OUT] chat=42 text="🍌 <b>Перевод на миньонский:</b>..." note="keyboard"
2026-12-23T20:42:08Z [CALLBACK] chat=42 user=(id=42 @username "Имя") data="papoy"
```

Смотреть в реальном времени:

```bash
tail -f ~/minion_bot.log
```

Файл лога и состояния лучше закрыть от других пользователей:

```bash
chmod 600 ~/minion_bot.log ~/minion_bot_state.json ~/minion_bot_token
```

Токен в лог не попадает. Если лог разрастётся, его можно очистить: `: > ~/minion_bot.log`.

## Защита от дублей

Два одновременно запущенных бота с одним токеном мешают друг другу: Telegram начинает отдавать апдейты с задержкой, кнопки «протухают» (`query is too old`), а сообщения обрабатываются дважды. Поэтому:

- `minion_bot.py --loop` берёт файловую блокировку `~/minion_bot_state.json.lock` и второй экземпляр сразу завершается с ошибкой;
- `minion_bot_worker.sh` ищет процессы бота по `/proc/*/cmdline`, а не только по PID-файлу; `restart`/`stop` останавливают все найденные экземпляры, `start`/`ensure` не запускают второй;
- действия воркера сериализуются блокировкой `~/minion_bot_worker.lock`.

Проверить, что процесс ровно один:

```bash
ps aux | grep '[m]inion_bot.py'
bash ~/yiisite-repo/.github/scripts/minion_bot_worker.sh status
```

## Тесты

```bash
python3 -m unittest discover -s .github/scripts -p 'test_minion_bot.py' -v
```
