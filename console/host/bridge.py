#!/usr/bin/env python3
"""Forward Pi input to Cemu's private socket and encode its RGB frames."""
import fcntl
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wire

TIMEOUT = 3


def forward(connection):
    # FFmpeg reads only Cemu's RGB output. This process writes input on the
    # other half of the same socket, independently of encoder backpressure.
    encoder = subprocess.Popen([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-filter_threads", "1",
        "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{wire.FRAME_WIDTH}x{wire.FRAME_HEIGHT}",
        "-framerate", "30", "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-tune", "zerolatency",
        "-pix_fmt", "yuv420p", "-b:v", "1300k", "-maxrate", "1600k", "-bufsize", "320k",
        "-g", "30", "-flush_packets", "1", "-f", "h264", "pipe:1",
    ], stdin=connection)
    try:
        while encoder.poll() is None:
            if not select.select([0], [], [], TIMEOUT)[0]:
                raise TimeoutError("GamePad input timed out")
            data = os.read(0, 4096)
            if not data:
                return
            pending = memoryview(data)
            deadline = time.monotonic() + TIMEOUT
            while pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([], [connection], [], remaining)[1]:
                    raise TimeoutError("Cemu stopped reading GamePad input")
                try:
                    pending = pending[connection.send(pending, socket.MSG_DONTWAIT):]
                except BlockingIOError:
                    continue
    finally:
        if encoder.poll() is None:
            encoder.terminate()
            try:
                encoder.wait(timeout=2)
            except subprocess.TimeoutExpired:
                encoder.kill()
                encoder.wait()


def main():
    runtime = Path(f"/run/user/{os.getuid()}/cemu-os")
    with (runtime / "remote.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        hello = bytearray()
        deadline = time.monotonic() + TIMEOUT
        while len(hello) < len(wire.HELLO):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([0], [], [], remaining)[0]:
                raise TimeoutError("GamePad handshake timed out")
            data = os.read(0, len(wire.HELLO) - len(hello))
            if not data:
                return
            hello.extend(data)
        if hello != wire.HELLO:
            raise ValueError("Unsupported GamePad protocol")

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.connect(str(runtime / "gamepad.sock"))
            forward(connection)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"Cemu-OS host: {exc}")
