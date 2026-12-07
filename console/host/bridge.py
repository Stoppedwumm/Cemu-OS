#!/usr/bin/env python3
"""SSH forced command. Run as the user logged in to the Cemu X11 session."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wire

from evdev import AbsInfo, UInput, ecodes as ev
from Xlib import X, display, error
from Xlib.ext import xtest


BUTTON_CODES = (
    ev.BTN_SOUTH, ev.BTN_EAST, ev.BTN_X, ev.BTN_Y,
    ev.BTN_SELECT, ev.BTN_MODE, ev.BTN_START, ev.BTN_THUMBL, ev.BTN_THUMBR,
    ev.BTN_TL, ev.BTN_TR,
)
AXIS_CODES = (ev.ABS_X, ev.ABS_Y, ev.ABS_RX, ev.ABS_RY, ev.ABS_Z, ev.ABS_RZ)
TIMEOUT = 3


class VirtualPad:
    def __init__(self):
        axes = [
            (code, AbsInfo(0, -32768 if i < 4 else 0, 32767, 0, 0, 0))
            for i, code in enumerate(AXIS_CODES)
        ]
        axes += [(code, AbsInfo(0, -1, 1, 0, 0, 0)) for code in (ev.ABS_HAT0X, ev.ABS_HAT0Y)]
        self.device = UInput({ev.EV_KEY: BUTTON_CODES, ev.EV_ABS: axes},
                             name="Cemu-OS Remote GamePad", bustype=ev.BUS_USB,
                             vendor=0x1209, product=0xCE01, version=1)
        self.previous = None

    def update(self, mask, axes):
        values = [(ev.EV_KEY, code, (mask >> i) & 1) for i, code in enumerate(BUTTON_CODES)]
        values += [(ev.EV_ABS, code, min(value, 32767)) for code, value in zip(AXIS_CODES, axes)]
        up, down, left, right = ((mask >> i) & 1 for i in range(11, 15))
        values += [(ev.EV_ABS, ev.ABS_HAT0X, right - left),
                   (ev.EV_ABS, ev.ABS_HAT0Y, down - up)]
        if values != self.previous:
            for event in values:
                self.device.write(*event)
            self.device.syn()
            self.previous = values


def find_window(connection, pattern):
    screen = connection.screen()
    root = screen.root
    window_list = root.get_full_property(connection.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
    if window_list is None:
        return None
    for xid in window_list.value:
        window = connection.create_resource_object("window", int(xid))
        try:
            if not pattern.search(window.get_wm_name() or ""):
                continue
            if window.get_attributes().map_state != X.IsViewable:
                continue
            geometry = window.get_geometry()
            position = root.translate_coords(window, 0, 0)
        except error.BadWindow:
            continue
        if (geometry.width >= 320 and geometry.height >= 180 and
                0 <= position.x <= screen.width_in_pixels - geometry.width and
                0 <= position.y <= screen.height_in_pixels - geometry.height and
                abs(geometry.width / geometry.height - 16 / 9) < 0.06):
            return window, geometry.width, geometry.height, position.x, position.y
    return None


def pointer_over(root, window):
    candidate = root.query_pointer().child
    while candidate:
        if candidate.id == window.id:
            return True
        candidate = candidate.query_pointer().child
    return False


class Video:
    def __init__(self, frame, output=None):
        window, width, height, _, _ = frame
        self.done = threading.Event()
        self.process = subprocess.Popen([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-filter_threads", "1",
            "-f", "rawvideo", "-pixel_format", "bgr0", "-video_size", f"{width}x{height}",
            "-framerate", "30", "-i", "pipe:0",
            "-an", "-vf", f"scale={wire.FRAME_WIDTH}:{wire.FRAME_HEIGHT}:flags=fast_bilinear,setsar=1",
            "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-tune", "zerolatency",
            "-pix_fmt", "yuv420p", "-b:v", "1300k", "-maxrate", "1600k", "-bufsize", "320k",
            "-g", "30", "-flush_packets", "1", "-f", "h264", "pipe:1",
        ], stdin=subprocess.PIPE, stdout=output)
        self.worker = threading.Thread(target=self.capture, args=(window.id, width, height), daemon=True)
        self.worker.start()

    def capture(self, xid, width, height):
        try:
            connection = display.Display()
            try:
                window = connection.create_resource_object("window", xid)
                while not self.done.is_set():
                    started = time.monotonic()
                    image = window.get_image(0, 0, width, height, X.ZPixmap, 0xFFFFFFFF)
                    if len(image.data) != width * height * 4:
                        raise ValueError("The host X11 display needs 24-bit TrueColor")
                    self.process.stdin.write(image.data)
                    self.done.wait(max(0, 1 / 30 - (time.monotonic() - started)))
            finally:
                connection.close()
        except (BrokenPipeError, OSError, ValueError, error.XError, error.DisplayConnectionError) as exc:
            if not self.done.is_set():
                print(f"Cemu-OS capture: {exc}", file=sys.stderr)
        finally:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            self.done.set()

    def close(self):
        self.done.set()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.worker.join(timeout=2)


def read_ready(fd, size, timeout):
    if not select.select([fd], [], [], timeout)[0]:
        raise TimeoutError("GamePad input timed out")
    return os.read(fd, size)


def run(connection, pattern):
    if not connection.has_extension("XTEST"):
        raise RuntimeError("The X11 session needs the XTEST extension")
    pending = bytearray()
    while len(pending) < len(wire.HELLO):
        data = read_ready(0, len(wire.HELLO) - len(pending), TIMEOUT)
        if not data:
            return
        pending.extend(data)
    if pending != wire.HELLO:
        raise ValueError("Unsupported GamePad protocol")

    pad = VirtualPad()
    video = None
    pressed = False
    previous_touch = None
    pending.clear()
    frame = None
    root = connection.screen().root
    next_scan = 0
    try:
        while video is None or (not video.done.is_set() and video.process.poll() is None):
            now = time.monotonic()
            if now >= next_scan:
                current = find_window(connection, pattern)
                if frame is not None and current != frame:
                    return
                if current is not None and video is None:
                    frame = current
                    video = Video(current)
                next_scan = now + 0.5
            chunk = read_ready(0, 4096, TIMEOUT)
            if not chunk:
                return
            pending.extend(chunk)
            while len(pending) >= wire.STATE.size:
                mask, lx, ly, rx, ry, lt, rt, down, x, y = wire.STATE.unpack_from(pending)
                del pending[:wire.STATE.size]
                pad.update(mask, (lx, ly, rx, ry, lt, rt))
                touch = (down, x, y)
                if frame is not None and touch != previous_touch and (down or pressed):
                    window, width, height, _, _ = frame
                    relative_x = x * (width - 1) // wire.COORD_MAX
                    relative_y = y * (height - 1) // wire.COORD_MAX
                    point = root.translate_coords(window, relative_x, relative_y)
                    # Only press if the GamePad window is actually under the pointer.
                    xtest.fake_input(connection, X.MotionNotify, root=root, x=point.x, y=point.y)
                    if down and not pressed and pointer_over(root, window):
                        xtest.fake_input(connection, X.ButtonPress, 1)
                        pressed = True
                    elif pressed and not down:
                        xtest.fake_input(connection, X.ButtonRelease, 1)
                        pressed = False
                    connection.flush()
                previous_touch = touch
    finally:
        try:
            if pressed:
                xtest.fake_input(connection, X.ButtonRelease, 1)
                connection.sync()
        finally:
            pad.device.close()
            if video is not None:
                video.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window-title", default=r"^GamePad View(?: - FPS:.*)?$")
    args = parser.parse_args()
    runtime = Path(f"/run/user/{os.getuid()}/cemu-os")
    with (runtime / "remote.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        session = json.loads((runtime / "display.json").read_text())
        os.environ.update(session)
        connection = display.Display()
        try:
            run(connection, re.compile(args.window_title))
        finally:
            connection.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, error.XError, error.DisplayConnectionError) as exc:
        sys.exit(f"Cemu-OS host: {exc}")
