import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wire
from host import bridge
from pi import client
from Xlib import X, Xatom, display
from Xlib.ext import xtest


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


@unittest.skipUnless(os.environ.get("CEMU_OS_X11_TEST"), "requires an isolated Xvfb session")
class X11Test(unittest.TestCase):
    def test_window_capture_decode_and_touch_target(self):
        connection = display.Display()
        self.addCleanup(connection.close)
        root = connection.screen().root
        window = root.create_window(100, 100, 640, 360, 0, X.CopyFromParent,
                                    X.InputOutput, X.CopyFromParent, background_pixel=0xff0000)
        window.set_wm_name("GamePad View")
        window.map()
        root.change_property(connection.intern_atom("_NET_CLIENT_LIST"), Xatom.WINDOW, 32, [window.id])
        connection.sync()
        frame = bridge.find_window(connection, re.compile("^GamePad View$"))
        found, width, height, _, _ = frame
        self.assertEqual((found.id, width, height), (window.id, 640, 360))
        self.assertEqual(bridge.find_window(connection, re.compile("^GamePad View$")), frame)
        xtest.fake_input(connection, X.MotionNotify, root=root, x=110, y=110)
        self.assertTrue(bridge.pointer_over(root, window))
        overlay = root.create_window(100, 100, 30, 30, 0, X.CopyFromParent,
                                     X.InputOutput, X.CopyFromParent)
        overlay.map()
        connection.sync()
        self.assertFalse(bridge.pointer_over(root, window))
        overlay.destroy()
        connection.sync()

        # Use the same streaming and decoding commands as the PC and Pi.
        encoder = bridge.Video(frame, output=subprocess.PIPE)
        self.addCleanup(encoder.process.stdout.close)
        self.addCleanup(encoder.close)
        decoder = client.start_decoder(encoder.process.stdout)
        self.addCleanup(decoder.stdout.close)
        self.addCleanup(client.stop, decoder)
        video = client.Video()
        reader = threading.Thread(target=video.read, args=(decoder.stdout,), daemon=True)
        reader.start()
        deadline = time.monotonic() + 8
        while video.frame is None and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertIsNotNone(video.frame)
        red, green, blue = video.frame[:3]
        self.assertGreater(red, 200)
        self.assertLess(max(green, blue), 25)
        client.stop(decoder)
        reader.join(timeout=2)
