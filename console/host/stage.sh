#!/bin/bash
set -euo pipefail
if [[ $# != 2 ]]; then
    echo "Usage: $0 ROOT CEMU_APPIMAGE" >&2
    exit 2
fi
root=$1
appimage=$2
console=$(cd "$(dirname "$0")/.." && pwd)
install -Dm755 "$appimage" "$root/opt/cemu-os/Cemu.AppImage"
install -Dm644 "$console/wire.py" "$root/opt/cemu-os/wire.py"
install -Dm755 "$console/host/session.sh" "$root/opt/cemu-os/host/session.sh"
install -Dm755 "$console/host/bridge.py" "$root/opt/cemu-os/host/bridge.py"
install -Dm644 "$console/host/cemu-os.desktop" "$root/usr/share/xsessions/cemu-os.desktop"
install -Dm644 "$console/host/70-cemu-os-uinput.rules" "$root/etc/udev/rules.d/70-cemu-os-uinput.rules"
install -d "$root/etc/modules-load.d"
printf 'uinput\n' > "$root/etc/modules-load.d/cemu-os.conf"
