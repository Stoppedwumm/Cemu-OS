#!/bin/bash
set -eu
config="${XDG_CONFIG_HOME:-$HOME/.config}/cemu-os"
if [[ ! -s "$config/host" ]]; then
    exec xmessage -center "Set the SSH alias in ~/.config/cemu-os/host first."
fi
xset s off
xset -dpms || true
exec /opt/cemu-os/pi/client.py "$(cat "$config/host")"
