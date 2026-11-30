#!/bin/sh
# Flatpak entry point. rclone authorize is at /app/bin/rclone (on PATH).
# xdg-open goes through org.freedesktop.portal.OpenURI so the host browser
# can open the localhost:53682 sign-in link. Skip Qt portal Settings queries
# when the session bus is missing (offscreen tests).
export BROWSER="${BROWSER:-xdg-open}"
if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
  extra="qt.qpa.xdgdesktopportal=false;qt.qpa.services=false"
  case "${QT_LOGGING_RULES:-}" in
    *xdgdesktopportal*) ;;
    "") export QT_LOGGING_RULES="$extra" ;;
    *) export QT_LOGGING_RULES="${QT_LOGGING_RULES};${extra}" ;;
  esac
fi
exec python3 -m forgesync "$@"
