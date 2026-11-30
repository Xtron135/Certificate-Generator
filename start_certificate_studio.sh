#!/usr/bin/env bash
# Certificate Studio launcher for Linux (and macOS).
# Double-click it in your file manager ("Run in Terminal") or run ./start_certificate_studio.sh
set -u
APPDIR="$(cd "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")" && pwd)"
cd "$APPDIR" || exit 1

# Started by double-click without a terminal? Re-open inside a terminal so messages are visible.
if [ ! -t 1 ] && [ -z "${CS_IN_TERMINAL:-}" ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
  export CS_IN_TERMINAL=1
  for t in x-terminal-emulator gnome-terminal konsole xfce4-terminal mate-terminal tilix lxterminal xterm; do
    if command -v "$t" >/dev/null 2>&1; then
      case "$t" in
        gnome-terminal|tilix) exec "$t" -- "$APPDIR/start_certificate_studio.sh" "$@" ;;
        xfce4-terminal|mate-terminal) exec "$t" -x "$APPDIR/start_certificate_studio.sh" "$@" ;;
        *) exec "$t" -e "$APPDIR/start_certificate_studio.sh" "$@" ;;
      esac
    fi
  done
fi

pause_exit() { echo; read -r -p "Press Enter to close this window..." _ || true; exit "${1:-1}"; }

echo
echo " ============================================"
echo "    Certificate Studio - starting..."
echo " ============================================"
echo

VENV="$APPDIR/.venv"
VPY="$VENV/bin/python"

if [ ! -x "$VPY" ]; then
  PY=""
  for c in python3 python3.13 python3.12 python3.11 python3.10 python3.9 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      PY="$c"; break
    fi
  done
  if [ -z "$PY" ]; then
    echo " Python 3.9 or newer is required."
    echo "   Ubuntu/Debian:  sudo apt install python3 python3-venv python3-pip"
    echo "   Fedora:         sudo dnf install python3"
    echo "   Arch:           sudo pacman -S python"
    pause_exit 1
  fi
  echo " Setting up Certificate Studio for the first time (this takes a few minutes)..."
  if ! "$PY" -m venv "$VENV"; then
    rm -rf "$VENV"
    echo
    echo " ERROR: Could not create a Python virtual environment."
    echo "   Ubuntu/Debian: sudo apt install python3-venv"
    pause_exit 1
  fi
fi

if ! cmp -s "$APPDIR/requirements.txt" "$VENV/requirements.installed"; then
  echo " Installing required components (needs internet the first time)..."
  "$VPY" -m pip install --disable-pip-version-check -q --upgrade pip
  if ! "$VPY" -m pip install --disable-pip-version-check -r "$APPDIR/requirements.txt"; then
    echo
    echo " ERROR: Installing the required components failed. Check your internet connection and try again."
    pause_exit 1
  fi
  cp "$APPDIR/requirements.txt" "$VENV/requirements.installed"
fi

if ! command -v tesseract >/dev/null 2>&1; then
  echo " (Optional) OCR for scanned PDFs: sudo apt install tesseract-ocr"
fi

"$VPY" "$APPDIR/backend/launcher.py" "$@"
RC=$?
if [ "$RC" -ne 0 ]; then
  echo " Certificate Studio stopped with an error (code $RC). Log: ~/.local/share/certificate-studio/logs/app.log"
  pause_exit "$RC"
fi
sleep 2
