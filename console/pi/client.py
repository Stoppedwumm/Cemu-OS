#!/usr/bin/env python3
"""Fullscreen Raspberry Pi GamePad client for an SSH host alias."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame
from pygame._sdl2 import controller

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wire

BUTTON_IDS = [getattr(pygame, f"CONTROLLER_BUTTON_{name}") for name in wire.BUTTONS]
AXIS_IDS = [getattr(pygame, f"CONTROLLER_AXIS_{name}") for name in wire.AXES]
FRAME_SIZE = wire.FRAME_WIDTH * wire.FRAME_HEIGHT * 3


def viewport(width, height):
    scale = min(width / wire.FRAME_WIDTH, height / wire.FRAME_HEIGHT)
    image_width = max(1, int(wire.FRAME_WIDTH * scale))
    image_height = max(1, int(wire.FRAME_HEIGHT * scale))
    return pygame.Rect((width - image_width) // 2, (height - image_height) // 2,
                       image_width, image_height)


def touch_position(rect, pos):
    x, y = pos
    return (
        max(0, min(wire.COORD_MAX, (x - rect.x) * wire.COORD_MAX // max(1, rect.width - 1))),
        max(0, min(wire.COORD_MAX, (y - rect.y) * wire.COORD_MAX // max(1, rect.height - 1))),
    )


class Video:
    def __init__(self):
        self.frame = None
        self.last_frame = None

    def read(self, stream):
        while frame := stream.read(FRAME_SIZE):
            if len(frame) != FRAME_SIZE:
                break
            self.last_frame = time.monotonic()
            self.frame = frame


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def start_decoder(stream):
    return subprocess.Popen([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-probesize", "32", "-analyzeduration", "0", "-flags", "low_delay",
        "-threads", "2", "-f", "h264", "-i", "pipe:0",
        "-an", "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "pipe:1",
    ], stdin=stream, stdout=subprocess.PIPE)


@contextmanager
def connect(host):
    video = Video()
    ssh = subprocess.Popen([
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "ClearAllForwardings=yes", "-o", "ConnectTimeout=5", "-o", "ServerAliveInterval=2",
        "-o", "ServerAliveCountMax=2", "--", host, "cemu-os-pad",
    ], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        # Keep the display loop responsive if Wi-Fi stalls. A state packet fits in PIPE_BUF.
        os.set_blocking(ssh.stdin.fileno(), False)
        os.write(ssh.stdin.fileno(), wire.HELLO)
        decoder = start_decoder(ssh.stdout)
        ssh.stdout.close()
        reader = threading.Thread(target=video.read, args=(decoder.stdout,), daemon=True)
        reader.start()
        try:
            yield ssh, decoder, video
        finally:
            stop(decoder)
            reader.join()
            decoder.stdout.close()
    finally:
        ssh.stdin.close()
        ssh.stdout.close()
        stop(ssh)


def new_controller():
    for index in range(controller.get_count()):
        if controller.is_controller(index):
            try:
                return controller.Controller(index)
            except pygame.error:
                continue
    return None


def state(pad, touching, point):
    if pad is None or not pad.attached():
        return wire.STATE.pack(0, *wire.NEUTRAL[1:7], touching, *point)
    mask = sum(int(pad.get_button(button)) << index for index, button in enumerate(BUTTON_IDS))
    sticks = [pad.get_axis(axis) for axis in AXIS_IDS[:4]]
    triggers = [max(0, min(32767, pad.get_axis(axis))) for axis in AXIS_IDS[4:]]
    return wire.STATE.pack(mask, *sticks, *triggers, touching, *point)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SSH alias configured on this Pi")
    parser.add_argument("--windowed", action="store_true", help="Use a preview window")
    args = parser.parse_args()
    pygame.display.init()
    pygame.font.init()
    controller.init()
    screen = pygame.display.set_mode((640, 360) if args.windowed else (0, 0),
                                     0 if args.windowed else pygame.FULLSCREEN)
    pygame.display.set_caption("Cemu-OS GamePad")
    pygame.mouse.set_visible(args.windowed)
    rect = viewport(*screen.get_size())
    font = pygame.font.Font(None, max(17, min(28, screen.get_width() // 20)))
    clock = pygame.time.Clock()
    pad = None
    scan_at = 0

    try:
        while True:
            try:
                with connect(args.host) as (ssh, decoder, video):
                    pressing = False
                    point = (0, 0)
                    previous_frame = None
                    waiting = font.render("Waiting for Cemu GamePad…", True, "white")
                    screen.fill("black")
                    screen.blit(waiting, waiting.get_rect(center=screen.get_rect().center))
                    pygame.display.flip()
                    blocked_since = None
                    while ssh.poll() is None and decoder.poll() is None:
                        now = time.monotonic()
                        if now >= scan_at:
                            if pad is not None and not pad.attached():
                                pad.quit()
                                pad = None
                            if pad is None:
                                pad = new_controller()
                            scan_at = now + 0.5
                        packets = []
                        for event in pygame.event.get():
                            if event.type == pygame.QUIT or (
                                    event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                                return
                            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                                pressing = rect.collidepoint(event.pos) and video.frame is not None
                                if pressing:
                                    point = touch_position(rect, event.pos)
                                    packets.append(state(pad, pressing, point))
                            elif event.type == pygame.MOUSEMOTION and pressing:
                                point = touch_position(rect, event.pos)
                            elif event.type == pygame.WINDOWFOCUSLOST or (
                                    event.type == pygame.MOUSEBUTTONUP and event.button == 1):
                                pressing = False
                                packets.append(state(pad, pressing, point))
                        packets.append(state(pad, pressing, point))
                        try:
                            for packet in packets:
                                os.write(ssh.stdin.fileno(), packet)
                            blocked_since = None
                        except BlockingIOError:
                            blocked_since = blocked_since or now
                            if now - blocked_since > 1:
                                break
                        current_frame = video.frame
                        if current_frame is not None and current_frame is not previous_frame:
                            image = pygame.image.frombuffer(current_frame, (wire.FRAME_WIDTH, wire.FRAME_HEIGHT), "RGB")
                            screen.blit(pygame.transform.scale(image, rect.size), rect)
                            pygame.display.flip()
                            previous_frame = current_frame
                        if video.last_frame is not None and now - video.last_frame > 4:
                            break
                        clock.tick(60)
            except (BrokenPipeError, OSError) as exc:
                print(f"Cemu-OS Pi: {exc}", file=sys.stderr)
            retry = font.render("GamePad disconnected. Reconnecting…", True, "white")
            screen.fill("black")
            screen.blit(retry, retry.get_rect(center=screen.get_rect().center))
            pygame.display.flip()
            end = time.monotonic() + 2
            while time.monotonic() < end:
                for event in pygame.event.get():
                    if event.type == pygame.QUIT or (
                            event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                        return
                clock.tick(30)
    finally:
        controller.quit()
        pygame.quit()


if __name__ == "__main__":
    main()
