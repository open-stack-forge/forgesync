#!/bin/sh
# Flatpak entry point. xdg-open goes through the OpenURI portal; skip Qt
# portal Settings queries when the session bus is missing (offscreen tests).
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
