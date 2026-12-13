#!/usr/bin/env bash
# ---------------------------------------------------------------------------
#  Запуск бота «в один клик» (Linux / macOS).
#
#  Использование:
#      ./start.sh              — подготовить окружение и запустить бота
#      ./start.sh --check      — только самодиагностика (сеть не нужна)
#      ./start.sh --reinstall  — переустановить зависимости
#
#  Скрипт идемпотентен: повторный запуск ничего не ломает.
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR=".venv"
MODE="run"

for arg in "$@"; do
  case "$arg" in
    --check) MODE="check" ;;
    --reinstall) rm -rf "$VENV_DIR" ;;
    -h|--help)
      sed -n '2,11p' "$0"
      exit 0
      ;;
    *)
      echo "❓ Неизвестный параметр: $arg (см. ./start.sh --help)" >&2
      exit 2
      ;;
  esac
done

say()  { printf '\033[1;36m%s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*"; }
fail() { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }

# --- 1. Python --------------------------------------------------------------
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  fail "❌ Не найден $PYTHON_BIN. Установите Python 3.11+ и повторите запуск."
fi

PY_VERSION="$("$PYTHON_BIN" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
say "🐍 Python $PY_VERSION найден"
"$PYTHON_BIN" - <<'PY' || fail "❌ Нужен Python 3.11 или новее."
import sys
raise SystemExit(0 if sys.version_info >= (3, 11) else 1)
PY

# --- 2. Виртуальное окружение ----------------------------------------------
if [ ! -d "$VENV_DIR" ]; then
  say "📦 Создаю виртуальное окружение $VENV_DIR (один раз)"
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

if ! python -c 'import aiogram' >/dev/null 2>&1; then
  say "⬇️  Устанавливаю зависимости (это займёт 1–3 минуты)"
  python -m pip install --quiet --upgrade pip
  python -m pip install --quiet -r requirements.txt
fi
say "✅ Зависимости на месте"

# --- 3. Файл .env -----------------------------------------------------------
if [ ! -f .env ]; then
  if [ -f .env.example ]; then
    cp .env.example .env
    warn "📝 Создан файл .env из .env.example."
    warn "   Откройте его и впишите BOT_TOKEN (и ADMIN_IDS), затем запустите снова:"
    warn "      nano .env        # или любой текстовый редактор"
    warn "      ./start.sh"
    exit 0
  fi
  fail "❌ Нет .env — скопируйте .env.example в .env и заполните BOT_TOKEN."
fi

# --- 4. Проверка конфигурации ----------------------------------------------
say "🩺 Проверяю конфигурацию и базу (без обращения к сети)"
if ! python -m app.doctor; then
  fail "❌ Диагностика нашла проблемы (см. ❌ выше). Исправьте и запустите снова."
fi

if [ "$MODE" = "check" ]; then
  say "✅ Проверка пройдена. Запуск бота: ./start.sh"
  exit 0
fi

# --- 5. Запуск --------------------------------------------------------------
say "🤖 Запускаю бота. Остановить: Ctrl+C"
exec python -m app.main
