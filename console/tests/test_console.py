import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wire
from pi import client

class InputTest(unittest.TestCase):
    def test_controller_neutral_with_touch(self):
        packet = client.state(None, True, (0, wire.COORD_MAX))
        self.assertEqual(wire.STATE.unpack(packet), (*wire.NEUTRAL[:7], True, 0, wire.COORD_MAX))

    def test_spi_panel_viewport_and_touch(self):
        rect = client.viewport(480, 320)
        self.assertEqual(tuple(rect), (0, 25, 480, 270))
        self.assertFalse(rect.collidepoint((240, 24)))
        self.assertEqual(client.touch_position(rect, rect.topleft), (0, 0))
        self.assertEqual(client.touch_position(rect, (479, 294)), (65535, 65535))
        self.assertEqual(client.touch_position(rect, (480, 320)), (65535, 65535))


class NativeTransportTest(unittest.TestCase):
    def test_fragmented_input_to_native_server_and_frame_to_pi(self):
        console = Path(__file__).resolve().parents[1]
        repo = console.parent
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            fixture = work / "native"
            subprocess.run([
                "g++", "-std=c++20", "-pthread", "-Wall", "-Wextra", "-Werror",
                "-I", str(repo / "src"), str(console / "tests/native_gamepad.cpp"),
                str(repo / "src/Common/ConsoleGamePad.cpp"), "-o", str(fixture),
            ], check=True)
            ipc = work / "gamepad.sock"
            server = subprocess.Popen([fixture], env={**os.environ, "CEMU_OS_GAMEPAD_SOCKET": str(ipc)})
            self.addCleanup(client.stop, server)
            deadline = time.monotonic() + 3
            while not ipc.exists() and server.poll() is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(ipc.exists())
            transport = subprocess.Popen([
                sys.executable, "-c",
                "import socket, sys; from host.bridge import forward; "
                "s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); forward(s)", str(ipc),
            ], cwd=console, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.addCleanup(transport.stdin.close)
            self.addCleanup(transport.stdout.close)
            self.addCleanup(client.stop, transport)
            decoder = client.start_decoder(transport.stdout)
            self.addCleanup(decoder.stdout.close)
            self.addCleanup(client.stop, decoder)
            video = client.Video()
            reader = threading.Thread(target=video.read, args=(decoder.stdout,), daemon=True)
            reader.start()
            packet = wire.STATE.pack(0x2101, -32768, 0, 0, 32767, 0, 21500, True, 4096, 65535)
            transport.stdin.write(packet[:5])
            transport.stdin.flush()
            time.sleep(0.02)
            transport.stdin.write(packet[5:])
            transport.stdin.flush()
            deadline = time.monotonic() + 6
            while video.frame is None and time.monotonic() < deadline and transport.poll() is None:
                transport.stdin.write(packet)
                transport.stdin.flush()
                time.sleep(0.03)
            self.assertIsNotNone(video.frame)
            red, green, blue = video.frame[:3]
            self.assertGreater(red, 200)
            self.assertLess(max(green, blue), 25)
            client.stop(decoder)
            reader.join(timeout=2)
