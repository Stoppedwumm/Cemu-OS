#!/bin/bash
set -eu
export LC_ALL=C.UTF-8
export SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1
export APPIMAGE_EXTRACT_AND_RUN=1

config="${XDG_CONFIG_HOME:-$HOME/.config}/cemu-os"
runtime="/run/user/$(id -u)/cemu-os"
umask 077
export CEMU_OS_GAMEPAD_SOCKET="$runtime/gamepad.sock"
export CEMU_OS_GAMES_DIR="${CEMU_OS_GAMES_DIR:-$HOME/Games/WiiU}"
mkdir -p "$config" "$runtime" "$CEMU_OS_GAMES_DIR"
exec 9>"$runtime/session.lock"
flock -n 9 || exit 1
rm -f "$CEMU_OS_GAMEPAD_SOCKET"
# Optional user-owned setup hook for display and HDMI audio routing.
if [[ -x "$config/display-setup" ]]; then
    "$config/display-setup" || echo "Cemu-OS: optional display setup failed" >&2
fi
xset s off
xset -dpms || true
openbox-session 9>&- &
wm=$!
trap 'rm -f "$CEMU_OS_GAMEPAD_SOCKET"; kill "$wm" 2>/dev/null || true' EXIT

cemu=/opt/cemu-os/Cemu.AppImage
if [[ -x "$config/launch" ]]; then
    "$config/launch" "$cemu" 9>&- || xmessage -center "Cemu exited. Open an Openbox terminal to check the logs."
else
    "$cemu" 9>&- || xmessage -center "Cemu exited. Open an Openbox terminal to check the logs."
fi
wait "$wm"
