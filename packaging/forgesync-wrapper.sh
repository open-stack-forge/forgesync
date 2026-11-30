#!/bin/sh
# Flatpak entry point. librclone is at /app/lib/librclone.so; the rclone
# binary at /app/bin/rclone is a fallback. Native OAuth opens the HTTPS
# identity-provider URL via QDesktopServices, then gio/xdg-open through
# org.freedesktop.portal.OpenURI. Skip Qt portal Settings queries when
# the session bus is missing (offscreen tests).
export BROWSER="${BROWSER:-xdg-open}"
export FORGESYNC_LIBRCLONE="${FORGESYNC_LIBRCLONE:-/app/lib/librclone.so}"
if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
  extra="qt.qpa.xdgdesktopportal=false;qt.qpa.services=false"
  case "${QT_LOGGING_RULES:-}" in
    *xdgdesktopportal*) ;;
    "") export QT_LOGGING_RULES="$extra" ;;
    *) export QT_LOGGING_RULES="${QT_LOGGING_RULES};${extra}" ;;
  esac
fi
exec python3 -m forgesync "$@"
