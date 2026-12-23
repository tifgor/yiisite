#!/bin/bash
# Keep Kevin the Minion bot running with long polling (instant replies).
#
# Cron watchdog usage:
#   * * * * * /bin/bash /path/to/minion_bot_worker.sh >> /path/to/minion_bot_worker.log 2>&1
#
# Manual:
#   minion_bot_worker.sh [ensure|start|stop|restart|status]
#
# Paths can be overridden with MINION_BOT_HOME, MINION_BOT_TOKEN_FILE,
# MINION_BOT_STATE_FILE, MINION_BOT_LOG_FILE, MINION_BOT_PID_FILE,
# MINION_BOT_PYTHON and MINION_BOT_POLL_TIMEOUT.

set -u
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
BOT_SCRIPT="$SCRIPT_DIR/minion_bot.py"

PASSWD_HOME="$(getent passwd "$(id -un)" 2>/dev/null | cut -d: -f6 || true)"
BASE_DIR="${MINION_BOT_HOME:-${PASSWD_HOME:-${HOME:-}}}"

TOKEN_FILE="${MINION_BOT_TOKEN_FILE:-$BASE_DIR/minion_bot_token}"
STATE_FILE="${MINION_BOT_STATE_FILE:-$BASE_DIR/minion_bot_state.json}"
LOG_FILE="${MINION_BOT_LOG_FILE:-$BASE_DIR/minion_bot.log}"
PID_FILE="${MINION_BOT_PID_FILE:-$BASE_DIR/minion_bot.pid}"
WORKER_LOCK="${MINION_BOT_WORKER_LOCK:-$BASE_DIR/minion_bot_worker.lock}"
POLL_TIMEOUT="${MINION_BOT_POLL_TIMEOUT:-5}"

python_is_supported() {
    local binary="$1"
    [ -n "$binary" ] && [ -x "$binary" ] || return 1
    "$binary" -c 'import sys, ssl, urllib.request; raise SystemExit(0 if sys.version_info >= (3, 7) else 1)' >/dev/null 2>&1
}

find_python() {
    if [ -n "${MINION_BOT_PYTHON:-}" ] && python_is_supported "${MINION_BOT_PYTHON}"; then
        printf '%s' "$MINION_BOT_PYTHON"
        return 0
    fi
    local candidate
    for candidate in \
        /usr/bin/python3.12 /usr/bin/python3.11 /usr/bin/python3.10 /usr/bin/python3.9 \
        /usr/bin/python3.8 /usr/bin/python3.7 /usr/bin/python3.6 \
        /usr/local/bin/python3 /usr/bin/python3 /opt/python3/bin/python3 \
        /usr/bin/python /usr/local/bin/python; do
        if python_is_supported "$candidate"; then
            printf '%s' "$candidate"
            return 0
        fi
    done
    for candidate in "$(command -v python3 2>/dev/null || true)" "$(command -v python 2>/dev/null || true)"; do
        if python_is_supported "$candidate"; then
            printf '%s' "$candidate"
            return 0
        fi
    done
    return 1
}

# All live Python processes running the bot, not just the PID from the file.
# Two pollers on the same token steal/duplicate each other's updates and make
# replies slow, so the worker always works with the complete list.
list_bot_pids() {
    local proc pid cmdline
    for proc in /proc/[0-9]*; do
        pid="${proc#/proc/}"
        [ -r "$proc/cmdline" ] || continue
        cmdline="$(tr '\0' ' ' < "$proc/cmdline" 2>/dev/null || true)"
        case "$cmdline" in
            *python*minion_bot.py*) printf '%s\n' "$pid" ;;
        esac
    done
}

read_pid() {
    if [ -f "$PID_FILE" ]; then
        tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true
    fi
}

is_running() {
    local pids first
    pids="$(list_bot_pids)"
    if [ -z "$pids" ]; then
        return 1
    fi
    first="$(printf '%s\n' "$pids" | head -n 1)"
    printf '%s\n' "$first" > "$PID_FILE" 2>/dev/null || true
    return 0
}

acquire_worker_lock() {
    command -v flock >/dev/null 2>&1 || return 0
    mkdir -p "$BASE_DIR" 2>/dev/null || true
    exec 9>"$WORKER_LOCK" || return 0
    if ! flock -w 30 9; then
        echo "ERROR: another minion_bot_worker is running" >&2
        return 1
    fi
}

start_bot() {
    local pids
    pids="$(list_bot_pids)"
    if [ -n "$pids" ]; then
        if [ "$(printf '%s\n' "$pids" | wc -l)" -gt 1 ]; then
            echo "WARNING: multiple minion_bot processes found: $(echo $pids); stopping extras" >&2
            stop_bot >/dev/null 2>&1 || true
        else
            printf '%s\n' "$pids" > "$PID_FILE" 2>/dev/null || true
            echo "minion_bot already running (pid $pids)"
            return 0
        fi
    fi
    if [ ! -f "$BOT_SCRIPT" ]; then
        echo "ERROR: bot script not found: $BOT_SCRIPT" >&2
        return 1
    fi
    if [ ! -f "$TOKEN_FILE" ]; then
        echo "ERROR: token file not found: $TOKEN_FILE" >&2
        return 1
    fi
    local python_bin
    python_bin="$(find_python)" || {
        echo "ERROR: Python 3.7+ not found; set MINION_BOT_PYTHON=/path/to/python3" >&2
        return 1
    }

    mkdir -p "$BASE_DIR"
    nohup "$python_bin" "$BOT_SCRIPT" --loop \
        --poll-timeout "$POLL_TIMEOUT" \
        --token-file "$TOKEN_FILE" \
        --state "$STATE_FILE" \
        >> "$LOG_FILE" 2>&1 < /dev/null &
    local pid=$!
    printf '%s\n' "$pid" > "$PID_FILE"
    sleep 1
    if kill -0 "$pid" 2>/dev/null; then
        echo "minion_bot started (pid $pid, python $python_bin)"
        return 0
    fi
    echo "ERROR: minion_bot failed to start; see $LOG_FILE" >&2
    rm -f "$PID_FILE"
    return 1
}

stop_bot() {
    local pids pid i
    pids="$(list_bot_pids)"
    if [ -z "$pids" ]; then
        rm -f "$PID_FILE"
        echo "minion_bot is not running"
        return 0
    fi
    for pid in $pids; do
        kill "$pid" 2>/dev/null || true
    done
    for i in 1 2 3 4 5 6 7 8 9 10; do
        pids="$(list_bot_pids)"
        if [ -z "$pids" ]; then
            break
        fi
        sleep 0.5
    done
    pids="$(list_bot_pids)"
    if [ -n "$pids" ]; then
        for pid in $pids; do
            kill -9 "$pid" 2>/dev/null || true
        done
    fi
    rm -f "$PID_FILE"
    echo "minion_bot stopped"
    return 0
}

case "${1:-ensure}" in
    ensure)
        acquire_worker_lock || exit 0
        if is_running; then
            exit 0
        fi
        # A stale pid file from a killed process is harmless; replace it.
        rm -f "$PID_FILE"
        start_bot
        ;;
    start)
        acquire_worker_lock || exit 1
        start_bot
        ;;
    stop)
        acquire_worker_lock || exit 1
        stop_bot
        ;;
    restart)
        acquire_worker_lock || exit 1
        stop_bot >/dev/null 2>&1 || true
        start_bot
        ;;
    status)
        if is_running; then
            echo "minion_bot is running (pid $(read_pid))"
        else
            echo "minion_bot is not running"
            exit 1
        fi
        ;;
    *)
        echo "Usage: $0 [ensure|start|stop|restart|status]" >&2
        exit 2
        ;;
esac
