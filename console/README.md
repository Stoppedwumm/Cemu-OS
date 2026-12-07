# Cemu-OS

Cemu-OS boots an x86-64 PC into Cemu on the TV. A Raspberry Pi 3 runs a separate
fullscreen client showing the Wii U GamePad view. The Waveshare GPIO screen
acts as the display and touchscreen. Pair a regular Bluetooth gamepad to the
Pi, or connect one over USB. The Pi sends its buttons, sticks, triggers and
touch coordinates to the PC over an authenticated SSH connection on your LAN.

## What you need

- An x86-64 PC with a Cemu-compatible graphics driver, connected to the TV.
- An extended second X11 output on the PC for Cemu's GamePad window. An
  HDMI/DisplayPort dummy plug with a 16:9 mode works when the GPU supports it.
  A second real monitor also works. The GamePad window must stay visible on
  that output for X11 capture. The Pi's LCD connects to the Pi, not to this output.
- A Pi 3 with Raspberry Pi OS Desktop, its Waveshare display and touch driver,
  and a Linux SDL-compatible controller. Put the PC and Pi on the same LAN.
  Ethernet on the PC and Wi-Fi on the Pi is a good starting configuration.
- Your own dumped Wii U games and any system files your titles require.

## Install the TV PC

### Bootable USB

The **Cemu-OS live image** Actions workflow builds an amd64 Debian 13
hybrid ISO. Download the ISO artifact from a successful run, extract the zip
and write the ISO to a USB drive using an image writer. Boot the PC from it.
It starts the Cemu session automatically as the live user `cemu`. The image
contains the pinned upstream Cemu 2.6 x86-64 AppImage. The same setup works with
a compatible build from this fork.

The live image runs without writing changes to the PC's OS. Treat it as a
trial until you configure [Debian Live persistence](https://live-team.pages.debian.net/live-manual/html/live-manual/customizing-run-time-behaviours.en.html#persistence)
or install the console session on Debian. Without persistence, pairings,
SSH host keys, Cemu settings and saves written to the live filesystem reset
on reboot. Use a persistent Debian install for regular use.

To build locally on an amd64 Debian 13 build machine:

```sh
sudo apt install live-build curl ca-certificates
sudo ./console/image/build.sh "$PWD/cemu-os-amd64.iso"
```

### Persistent Debian 13 install

Install Debian 13 with networking and graphics drivers for your PC, then run
this from the repository with your normal TV-session username and
[Cemu's Linux AppImage](https://github.com/cemu-project/Cemu/releases):

```sh
sudo ./console/host/install.sh "$USER" /path/to/Cemu.AppImage
```

Reboot and choose **Cemu-OS** at the LightDM login screen. If another display
manager is already installed, you can select the Cemu-OS X11 session there
instead. For a dedicated console, LightDM can be configured locally to
autologin to this session. Keep the console account separate from any
administrative account if you enable autologin.

### Set up Cemu

1. Set the TV as the primary X11 output and extend it onto the dummy or
   second monitor. Open an Openbox terminal from the desktop context menu
   and run `xrandr --query` to see the connector names. For example, with
   the TV on `HDMI-1` and the dummy on `DP-1`:

   ```sh
   xrandr --output HDMI-1 --auto --primary --output DP-1 --mode 1280x720 --right-of HDMI-1
   ```

   Use a mode listed for your dummy output. To apply this at every login,
   put the command and a `#!/bin/sh` line in
   `~/.config/cemu-os/display-setup` and make the file executable.
2. Add your games directory in Cemu. Enable **Options → Separate GamePad
   view**, then move that window onto the secondary output. Focus it and press
   **F11** to fill that output. Cemu keeps the regular game view on the TV.
   If a game stretches the GamePad image, use a 16:9 secondary mode.
3. After the Pi connects, open **Options → Input settings** on the PC. Set
   Controller 1 to **Wii U GamePad**, choose **SDLController**, and select
   **Cemu-OS Remote GamePad**. Map the buttons and save the profile. The
   virtual controller is available while the Pi is connected, even while
   the Pi is waiting for video.
4. Launch a game from Cemu and use its fullscreen control on the TV.
   To boot straight into a particular title later, create an executable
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
| Pi waits for video | Verify **Separate GamePad view** is open, fully visible on the secondary X11 output, and roughly 16:9. The host matches the English **GamePad View** title by default. Localized builds can pass `--window-title '…'` in the forced command. |
| Virtual controller is missing | Reboot after installing, check `id` includes `cemu-pad`, and verify `ls -l /dev/uinput`. Start the Pi client before opening Cemu input settings. |
| Touch is offset or inverted | Correct the Pi's display rotation and touchscreen calibration first. The client maps only the active 16:9 picture to Cemu, including on 480×320 panels. |
| Video stutters | Try Ethernet on the PC and check the Pi's Wi-Fi signal. The stream is H.264 at 640×360 and 30 fps. LCD SPI transfer speed and the Pi's decoding load also affect smoothness. |
| SSH host key changes after reboot | A fresh live image generates a new host key. Verify its fingerprint on the host again or enable persistence. |

This version carries video, single-touch input and standard controller inputs.
Audio plays on the TV. The bridge currently has no GamePad audio, gyro,
rumble, microphone, NFC or Bluetooth video transport. It supports one Pi per
Cemu session.
