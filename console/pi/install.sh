#!/bin/bash
set -euo pipefail
if [[ $EUID != 0 ]]; then
    echo "Usage: sudo $0" >&2
    exit 2
fi
console=$(cd "$(dirname "$0")/.." && pwd)
apt-get update
apt-get install -y ffmpeg openssh-client python3-pygame bluez x11-utils x11-xserver-utils
install -Dm644 "$console/wire.py" /opt/cemu-os/wire.py
install -Dm755 "$console/pi/client.py" /opt/cemu-os/pi/client.py
install -Dm755 "$console/pi/session.sh" /opt/cemu-os/pi/session.sh
install -Dm644 "$console/pi/cemu-os-pad.desktop" /usr/share/xsessions/cemu-os-pad.desktop
