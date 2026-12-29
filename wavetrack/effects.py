"""Render gesture reactions in the shared MJPEG preview."""
import logging
from pathlib import Path

import cv2

from .landmarks import Detection, draw_overlay

PORTRAIT = Path(__file__).with_name("static") / "erdogan.jpg"
HITMARKER_SECONDS = .85
CENSOR_HOLD_SECONDS = .20
PORTRAIT_CONFIRM_SECONDS = .12


def hand_bounds(hand: Detection):
    xs, ys = zip(*hand.landmarks)
    return min(xs), min(ys), max(xs), max(ys)


def blur_hand(frame, bounds):
    height, width = frame.shape[:2]
    x0, y0, x1, y1 = bounds
    padding = max(10, round(.23 * max((x1 - x0) * width, (y1 - y0) * height)))
    left, right = max(0, int(x0 * width) - padding), min(width, int(x1 * width) + padding)
    top, bottom = max(0, int(y0 * height) - padding), min(height, int(y1 * height) + padding)
    if right <= left or bottom <= top:
        return
    region = frame[top:bottom, left:right]
    # Downsample before blurring so the effect stays strong and cheap at any resolution.
    coarse = cv2.resize(region, (7, 7), interpolation=cv2.INTER_AREA)
    coarse = cv2.GaussianBlur(coarse, (5, 5), 0)
    region[:] = cv2.resize(coarse, (right - left, bottom - top), interpolation=cv2.INTER_LINEAR)


class HandEffects:
    def __init__(self, portrait_path=PORTRAIT):
        self.portrait = cv2.imread(str(portrait_path)) if portrait_path.is_file() else None
        if self.portrait is None:
            logging.getLogger(__name__).warning("Gesture portrait could not be loaded: %s", portrait_path)
        self.portrait_preview = None
        self.portrait_height = 0
        self.clear()

    def clear(self):
        self.wave_at = float("-inf")
        self.marker = None
        self.censor_until = self.portrait_until = float("-inf")
        self.mask = None
        self.rabia_since = None
        self.portrait_on_left = False

    def render(self, frame, hand, now, wave_at):
        if wave_at != self.wave_at:
            self.wave_at = wave_at
            self.marker = hand_bounds(hand) if hand and now - wave_at < HITMARKER_SECONDS else None

        pose = hand.pose if hand else None
        if pose == "middle_finger":
            self.censor_until = now + CENSOR_HOLD_SECONDS
        if now < self.censor_until:
            if hand:
                self.mask = hand_bounds(hand)
            if self.mask:
                blur_hand(frame, self.mask)
            self.rabia_since = None
            self.portrait_until = float("-inf")
            visible_pose = "middle_finger"
        else:
            if hand:
                draw_overlay(frame, hand)
            visible_pose = self.render_rabia(frame, hand, pose, now)

        if self.marker and now - self.wave_at < HITMARKER_SECONDS:
            self.draw_hitmarker(frame, now - self.wave_at)
        return visible_pose

    def draw_hitmarker(self, frame, age):
        height, width = frame.shape[:2]
        x0, y0, x1, y1 = self.marker
        scale = max(.6, min(2.4, height / 380))
        font = cv2.FONT_HERSHEY_DUPLEX
        (text_width, text_height), baseline = cv2.getTextSize("+1", font, scale, 3)
        gap = max(10, round(width * .025))
        x = round(x1 * width) + gap
        if x + text_width + gap >= width:
            x = round(x0 * width) - text_width - gap
        x = max(4, min(x, width - text_width - 4))
        rise = round((age / HITMARKER_SECONDS) * height * .075)
        y = round((y0 + y1) * .5 * height) - rise
        y = max(text_height + 5, min(y, height - baseline - 5))
        top, left = y - text_height - 5, max(0, x - 5)
        region = frame[top:y + baseline + 5, left:x + text_width + 5]
        painted = region.copy()
        origin = (x - left, y - top)
        cv2.putText(painted, "+1", origin, font, scale, (17, 25, 19), 7, cv2.LINE_AA)
        cv2.putText(painted, "+1", origin, font, scale, (171, 255, 185), 3, cv2.LINE_AA)
        opacity = min(1.0, (HITMARKER_SECONDS - age) / .28)
        cv2.addWeighted(painted, opacity, region, 1 - opacity, 0, dst=region)

    def render_rabia(self, frame, hand, pose, now):
        if pose == "rabia":
            if self.rabia_since is None:
                self.rabia_since = now
                self.portrait_on_left = hand.motion.palm_x > .5
            if now - self.rabia_since >= PORTRAIT_CONFIRM_SECONDS:
                self.portrait_until = now + .16
        else:
            self.rabia_since = None
        if now >= self.portrait_until or self.portrait is None:
            return None

        height, width = frame.shape[:2]
        target_height = min(round(height * .34), width // 3)
        if target_height < 32:
            return None
        if self.portrait_height != target_height:
            original_height, original_width = self.portrait.shape[:2]
            target_width = round(target_height * original_width / original_height)
            self.portrait_preview = cv2.resize(self.portrait, (target_width, target_height),
                                              interpolation=cv2.INTER_AREA)
            self.portrait_height = target_height
        photo = self.portrait_preview
        photo_height, photo_width = photo.shape[:2]
        margin = max(6, width // 48)
        x = margin if self.portrait_on_left else width - margin - photo_width
        y = margin
        footer = max(13, height // 32)
        cv2.rectangle(frame, (x - 2, y - 2), (x + photo_width + 1, y + photo_height + footer),
                      (26, 41, 30), -1)
        frame[y:y + photo_height, x:x + photo_width] = photo
        cv2.putText(frame, "Kremlin.ru", (x + 2, y + photo_height + footer - 3),
                    cv2.FONT_HERSHEY_SIMPLEX, min(.55, photo_width / 180),
                    (220, 233, 222), 1, cv2.LINE_AA)
        return "rabia"
