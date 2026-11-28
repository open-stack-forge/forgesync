#!/usr/bin/env bash
# Install ForgeSync for the current user and register a desktop entry.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
cd "$ROOT"

python3 -m pip install --user .

BIN="$(command -v forgesync || true)"
if [[ -z "${BIN}" && -x "${HOME}/.local/bin/forgesync" ]]; then
  BIN="${HOME}/.local/bin/forgesync"
fi
if [[ -z "${BIN}" ]]; then
  BIN="forgesync"
fi

APP_DIR="${PREFIX}/share/applications"
ICON_DIR="${PREFIX}/share/icons/hicolor/scalable/apps"
mkdir -p "${APP_DIR}" "${ICON_DIR}"
install -Dm644 "${ROOT}/share/icons/hicolor/scalable/apps/forgesync.svg" \
  "${ICON_DIR}/forgesync.svg"

python3 - "${ROOT}/share/applications/forgesync.desktop" "${APP_DIR}/forgesync.desktop" "${BIN}" <<'PY'
import pathlib, sys
source, dest, binary = sys.argv[1:]
text = pathlib.Path(source).read_text(encoding="utf-8")
text = text.replace("Exec=forgesync", f"Exec={binary}", 1)
pathlib.Path(dest).write_text(text, encoding="utf-8")
PY

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f "${PREFIX}/share/icons/hicolor" || true
fi

echo "ForgeSync is installed."
if ! command -v rclone >/dev/null 2>&1; then
  echo "rclone was not found. ForgeSync needs rclone 1.66 or newer."
  echo "See https://rclone.org/install/ or run the command suggested in the app."
fi
echo "Start it with: ${BIN}"
