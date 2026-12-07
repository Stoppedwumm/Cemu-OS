#!/bin/bash
set -euo pipefail
if [[ $EUID != 0 || $# != 2 || $1 == root ]]; then
    echo "Usage: sudo $0 NON_ROOT_CONSOLE_USER CEMU_X86_64_APPIMAGE" >&2
    exit 2
fi
getent passwd "$1" >/dev/null
test -r "$2"
console=$(cd "$(dirname "$0")/.." && pwd)
mapfile -t packages < "$console/host/packages.list"
apt-get update
apt-get install -y "${packages[@]}"
"$console/host/stage.sh" / "$2"
echo "Reboot and select Cemu-OS on the LightDM login screen."
