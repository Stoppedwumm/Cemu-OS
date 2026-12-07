# Cemu-OS

Cemu-OS boots an x86-64 PC into Cemu on the TV. A Raspberry Pi 3 runs a separate fullscreen client showing the Wii U GamePad
view. Cemu sends the emulated GamePad image directly from its Vulkan or OpenGL
renderer and receives the Pi's touch, buttons, sticks and triggers directly.
Console mode provides the emulated GamePad automatically and starts games
fullscreen on the TV. A second monitor and HDMI dummy plug are unnecessary.

Pair a Bluetooth gamepad to the Pi or connect one over USB. The Pi communicates
with the PC over authenticated SSH on your LAN.

## What you need

- An x86-64 PC with a Cemu-compatible graphics driver, connected to the TV.
- A Pi 3 with Raspberry Pi OS Desktop, its Waveshare display and touch driver,
  and a Linux SDL-compatible controller. Put the PC and Pi on the same LAN.
- Your own dumped Wii U games and any system files your titles require.

## Install the TV PC

### Bootable USB

The **Cemu-OS live image** Actions workflow builds an amd64 Debian 13
hybrid ISO. Download the ISO artifact from a successful run, extract the zip
and write the ISO to a USB drive using an image writer. Boot the PC from it.
It starts the Cemu session automatically as the live user `cemu`. The image
contains the Cemu AppImage built from the same commit, with the direct GamePad
transport enabled by its console session.

The live image runs without writing changes to the PC's OS. Treat it as a
trial until you configure [Debian Live persistence](https://live-team.pages.debian.net/live-manual/html/live-manual/customizing-run-time-behaviours.en.html#persistence)
or install the console session on Debian. Without persistence, pairings,
SSH host keys, Cemu settings and saves written to the live filesystem reset
on reboot. Use a persistent Debian install for regular use.

To build locally on an amd64 Debian 13 build machine:

```sh
sudo apt install live-build ca-certificates
sudo ./console/image/build.sh "$PWD/cemu-os-amd64.iso" /path/to/Cemu-OS.AppImage
```

### Persistent Debian 13 install

Install Debian 13 with networking and graphics drivers for your PC, then run
this from the repository with your normal TV-session username and the
`cemu-appimage-x64` artifact from the Cemu-OS Actions run:

```sh
sudo ./console/host/install.sh "$USER" /path/to/Cemu-OS.AppImage
```

Reboot and choose **Cemu-OS** at the LightDM login screen. If another display
manager is already installed, you can select the Cemu-OS X11 session there
instead. For a dedicated console, LightDM can be configured locally to
autologin to this session. Keep the console account separate from any
administrative account if you enable autologin.

### Add games

Copy your dumped games to `~/Games/WiiU` for the TV-session user. Open a game
from the Cemu library on the TV. The Pi starts showing the GamePad when the
game emits its first GamePad frame. The face buttons follow their positions,
so an Xbox-style controller's right face button acts as Wii U **A**.

To start a particular game at boot, create an executable
`~/.config/cemu-os/launch`:

```sh
#!/bin/sh
exec "$1" --game "/path/to/your/game.wua" --fullscreen
```

## Set up the Raspberry Pi 3

1. Install Raspberry Pi OS Desktop. Follow the [Waveshare model's wiki](https://www.waveshare.com/wiki/Main_Page)
   for the exact GPIO LCD revision (for example
   [3.5-inch RPi LCD (C)](https://www.waveshare.com/wiki/3.5inch_RPi_LCD_(C))).
   Confirm the LCD shows the Pi desktop and touching all four corners moves
   the pointer correctly. For the dedicated boot session, the panel and touch
   driver must work in X11. Apply rotation and touch calibration before this
   step if your panel needs them. Use the Pi's LCD as the only or primary
   display.
2. Pair your Bluetooth controller using Raspberry Pi OS Bluetooth settings
   and test it locally. A USB controller uses the same client. Install:

   ```sh
   sudo ./console/pi/install.sh
   ssh-keygen -t ed25519 -N '' -f ~/.ssh/cemu-os-pad
   ```

   Use this dedicated key for the GamePad. On the TV PC, add one line to
   the console user's `~/.ssh/authorized_keys`, replacing `ssh-ed25519 …`
   with the **complete public key line** from `~/.ssh/cemu-os-pad.pub` on
   the Pi:

   ```text
   restrict,command="/opt/cemu-os/host/bridge.py" ssh-ed25519 …
   ```

   Set the PC account's `~/.ssh` directory to mode 700 and its
   `authorized_keys` file to mode 600. On the live image, generate unique
   SSH host keys with `sudo ssh-keygen -A` and start SSH with
   `sudo systemctl start ssh`. SSH on an installed Debian system can be started
   with the same systemctl command if it is stopped. On the PC, display the
   server fingerprint with
   `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`.
3. On the Pi, add a host alias to `~/.ssh/config`. Substitute the PC's LAN
   IP and the name of its logged-in Cemu user:

   ```sshconfig
   Host cemu-pad
       HostName 192.168.1.50
       User cemu
       IdentityFile ~/.ssh/cemu-os-pad
       IdentitiesOnly yes
   ```

   Run `ssh -T -o HostKeyAlgorithms=ssh-ed25519 cemu-pad </dev/null` once
   and compare the fingerprint before accepting. A silent exit is expected
   when a Cemu-OS session is running. Then start the client:

   ```sh
   /opt/cemu-os/pi/client.py cemu-pad
   ```

   To select the dedicated **Cemu-OS GamePad** X11 session at login, first set
   the alias:

   ```sh
   mkdir -p ~/.config/cemu-os
   printf '%s\n' cemu-pad > ~/.config/cemu-os/host
   ```

   Select that session in LightDM after logging out. To boot directly to
   it on a dedicated Pi, use the same session name `cemu-os-pad` in
   LightDM's `autologin-session` setting and set `autologin-user` to your Pi
   username. Use **Esc** on a keyboard to exit the client.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Pi waits for video | Start a game that uses the GamePad screen. Use the Cemu-OS session and the AppImage from its build. |
| Pi keeps reconnecting | Check the PC is logged in to the Cemu-OS session, Cemu is running, and the Pi can reach the PC over SSH. |
| Touch is offset or inverted | Correct the Pi's display rotation and touchscreen calibration first. The client maps only the active 16:9 picture to Cemu, including on 480×320 panels. |
| Video stutters | Try Ethernet on the PC and check the Pi's Wi-Fi signal. The stream is H.264 at 640×360 and 30 fps. LCD SPI transfer speed and the Pi's decoding load also affect smoothness. |
| SSH host key changes after reboot | A fresh live image generates a new host key. Verify its fingerprint on the host again or enable persistence. |

This version carries video, single-touch input and standard controller inputs.
Audio plays on the TV. The stream is taken before desktop overlays are composited. The bridge currently has no GamePad audio, gyro,
rumble, microphone, NFC or Bluetooth video transport. It supports one Pi per
Cemu session.
