"""Cemu-OS GamePad protocol. Input goes to SSH stdin, Annex B H.264 returns."""
import struct

HELLO = b"CEMU-OS-PAD/1\n"
FRAME_WIDTH, FRAME_HEIGHT = 640, 360
COORD_MAX = 65535
BUTTONS = (
    "A", "B", "X", "Y", "BACK", "GUIDE", "START", "LEFTSTICK", "RIGHTSTICK",
    "LEFTSHOULDER", "RIGHTSHOULDER", "DPAD_UP", "DPAD_DOWN", "DPAD_LEFT", "DPAD_RIGHT",
)
AXES = ("LEFTX", "LEFTY", "RIGHTX", "RIGHTY", "TRIGGERLEFT", "TRIGGERRIGHT")
STATE = struct.Struct("!H4h2H?2H")
NEUTRAL = (0, 0, 0, 0, 0, 0, 0, False, 0, 0)
