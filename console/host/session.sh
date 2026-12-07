#!/bin/bash
set -eu
export LC_ALL=C.UTF-8
export SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1
export APPIMAGE_EXTRACT_AND_RUN=1

config="${XDG_CONFIG_HOME:-$HOME/.config}/cemu-os"
runtime="/run/user/$(id -u)/cemu-os"
umask 077
mkdir -p "$config" "$runtime"
# Optional user-owned setup hook for xrandr and HDMI audio routing.
if [[ -x "$config/display-setup" ]]; then
    "$config/display-setup"
fi
xset s off
xset -dpms || true
python3 - "$runtime/display.json" <<'PY'
import json
import os
import sys

with open(sys.argv[1] + ".new", "w") as session:
    json.dump({key: os.environ[key] for key in ("DISPLAY", "XAUTHORITY") if key in os.environ}, session)
os.replace(sys.argv[1] + ".new", sys.argv[1])
PY
openbox-session &
wm=$!
trap 'rm -f "$runtime/display.json"; kill "$wm" 2>/dev/null || true' EXIT

cemu=/opt/cemu-os/Cemu.AppImage
if [[ -x "$config/launch" ]]; then
    "$config/launch" "$cemu" || xmessage -center "Cemu exited. Open an Openbox terminal to check the logs."
else
    "$cemu" || xmessage -center "Cemu exited. Open an Openbox terminal to check the logs."
fi
# Keep the console session open so the operator can reopen Cemu or log out.
wait "$wm"
