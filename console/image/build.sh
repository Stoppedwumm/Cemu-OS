#!/bin/bash
set -euo pipefail
if [[ $EUID != 0 || $# != 1 ]]; then
    echo "Usage: sudo $0 /absolute/path/to/output.iso" >&2
    exit 2
fi
console=$(cd "$(dirname "$0")/.." && pwd)
output=$(realpath -m "$1")
work=$(mktemp -d)
# Keep a failed live-build tree for diagnosis and for lb clean to remove any mounts.
trap 'code=$?; if [[ $code == 0 ]]; then rm -rf "$work"; else echo "Build directory: $work" >&2; fi' EXIT
cd "$work"
appimage="$work/Cemu.AppImage"
curl --fail --location --retry 3 \
    https://github.com/cemu-project/Cemu/releases/download/v2.6/Cemu-2.6-x86_64.AppImage \
    --output "$appimage"
printf '%s  %s\n' 0c20c4aeb800bb13d9bab9474ef45a6f8fcde6402cad9b32ac2a1bbd03186313 "$appimage" |
    sha256sum --check
lb config --mode debian --distribution trixie --architectures amd64 \
    --binary-images iso-hybrid --bootloaders "syslinux grub-efi" \
    --archive-areas "main contrib non-free-firmware" \
    --debian-installer none --iso-volume "Cemu-OS" \
    --bootappend-live "boot=live components username=cemu hostname=cemu-os"
install -Dm644 "$console/host/packages.list" config/package-lists/cemu-os.list.chroot
cat >> config/package-lists/cemu-os.list.chroot <<'PACKAGES'
firmware-amd-graphics
firmware-iwlwifi
firmware-realtek
network-manager
PACKAGES
root=config/includes.chroot
"$console/host/stage.sh" "$root" "$appimage"
install -d "$root/etc/lightdm/lightdm.conf.d" "$root/etc/ssh/sshd_config.d"
cat > "$root/etc/lightdm/lightdm.conf.d/60-cemu-os.conf" <<'CONFIG'
[Seat:*]
user-session=cemu-os
autologin-session=cemu-os
autologin-user=cemu
autologin-user-timeout=0
CONFIG
cat > "$root/etc/ssh/sshd_config.d/00-cemu-os-live.conf" <<'CONFIG'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
CONFIG
install -d config/hooks/live
cat > config/hooks/live/0900-cemu-os.hook.chroot <<'HOOK'
#!/bin/sh
set -eu
groupadd -f cemu-pad
systemctl disable ssh.service
# Generate a unique host identity at setup time on each boot or persistence volume.
rm -f /etc/ssh/ssh_host_*_key /etc/ssh/ssh_host_*_key.pub
HOOK
chmod +x config/hooks/live/0900-cemu-os.hook.chroot
install -d "$root/usr/lib/live/config"
cat > "$root/usr/lib/live/config/1100-cemu-os" <<'HOOK'
#!/bin/sh
set -eu
usermod -aG cemu-pad cemu
HOOK
chmod +x "$root/usr/lib/live/config/1100-cemu-os"
lb build
install -Dm644 live-image-amd64.hybrid.iso "$output"
