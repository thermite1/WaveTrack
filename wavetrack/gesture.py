"""Time-based wave recognition, independent of cameras and MediaPipe."""
from dataclasses import dataclass
from math import exp
from .config import Gesture


@dataclass(frozen=True)
class HandMotion:
    wrist_x: float
    palm_x: float
    palm_y: float
    size: float
    angle: float  # radians clockwise from image up
    open_palm: bool


class WaveCounter:
    def __init__(self, settings: Gesture = Gesture()):
        self.settings = settings
        self.sensitivity = settings.sensitivity
        self.reset()

    def reset(self):
        self.count = 0
        self.last_wave = float("-inf")
        self.clear_motion()

    def clear_motion(self):
        self.phase = "ready"
        self.mode = None
        self.direction = None
        self.last_time = None
        self.last_hand = None
        self.smoothed = {}
        self.anchors = {}
        self.seed_times = {}
        self.size = 0.0
        self.sign = 0
        self.extreme_time = self.leg_start = 0.0

    def update(self, hand: HandMotion | None, now: float) -> bool:
        if hand is None or not hand.open_palm or hand.size <= 0:
            self.clear_motion()
            return False

        if self.last_time is not None:
            gap = now - self.last_time
            jump = abs(hand.palm_x - self.last_hand.palm_x) + abs(hand.palm_y - self.last_hand.palm_y)
            size_ratio = hand.size / self.last_hand.size
            if gap <= 0 or gap > self.settings.max_gap_seconds or jump > 2.0 * max(hand.size, self.size) or not .55 <= size_ratio <= 1.8:
                self.clear_motion()

        signals = {"slide": .85 * hand.wrist_x + .15 * hand.palm_x, "tilt": hand.angle}
        if self.last_time is None:
            self.smoothed = signals
            self.anchors = signals.copy()
            self.seed_times = dict.fromkeys(signals, now)
            self.size = hand.size
            self.last_time, self.last_hand = now, hand
            return False

        dt = now - self.last_time
        alpha = 1 - exp(-dt / self.settings.smoothing_seconds)
        self.size += (1 - exp(-dt / .25)) * (hand.size - self.size)
        previous = self.smoothed.copy()
        for mode, value in signals.items():
            self.smoothed[mode] += alpha * (value - self.smoothed[mode])
        self.last_time, self.last_hand = now, hand

        factor = 1.35 - .007 * self.sensitivity
        thresholds = {"slide": self.size * .85 * factor, "tilt": .52 * factor}
        mode = self.mode or max(signals, key=lambda key: abs(self.smoothed[key] - self.anchors[key]) / thresholds[key])
        change = self.smoothed[mode] - previous[mode]
        deadband = thresholds[mode] * .025
        self.direction = "Right" if change > deadband else "Left" if change < -deadband else None

        if self.phase == "ready":
            # Hold a stable baseline through jitter, but age it out during very slow drift.
            for key, value in self.smoothed.items():
                if abs(value - self.anchors[key]) < thresholds[key] * .12:
                    self.seed_times[key] = now
                elif now - self.seed_times[key] > self.settings.max_leg_seconds:
                    self.anchors[key], self.seed_times[key] = value, now
            displacement = self.smoothed[mode] - self.anchors[mode]
            if abs(displacement) >= thresholds[mode]:
                self.mode, self.sign = mode, 1 if displacement > 0 else -1
                self.leg_start = self.seed_times[mode]
                self.extreme = self.smoothed[mode]
                self.extreme_time = now
                self.phase = "outbound"
            return False

        value, amplitude = self.smoothed[mode], thresholds[mode]
        hysteresis = .23 * amplitude
        if self.phase == "settling":
            if (value - self.extreme) * self.sign < 0:
                self.extreme, self.extreme_time = value, now
            elif (value - self.extreme) * self.sign >= hysteresis:
                self.anchors[mode] = self.extreme
                self.leg_start = self.extreme_time
                self.extreme, self.extreme_time = value, now
                self.phase = "outbound"
            if now - self.last_wave > self.settings.max_leg_seconds:
                self.clear_motion()
            return False

        if self.phase == "outbound":
            if now - self.leg_start > self.settings.max_leg_seconds:
                self.clear_motion()
            elif (value - self.extreme) * self.sign > 0:
                self.extreme, self.extreme_time = value, now
            elif (self.extreme - value) * self.sign >= hysteresis:
                duration = self.extreme_time - self.leg_start
                if duration < self.settings.min_leg_seconds or (self.extreme - self.anchors[mode]) * self.sign < amplitude:
                    self.clear_motion()
                else:
                    self.phase = "returning"
                    self.return_edge = value
            return False

        if now - self.extreme_time > self.settings.max_leg_seconds or (value - self.return_edge) * self.sign > hysteresis:
            self.clear_motion()
            return False
        if (value - self.return_edge) * self.sign < 0:
            self.return_edge = value
        if (value - self.anchors[mode]) * self.sign > .24 * amplitude or (self.extreme - value) * self.sign < .90 * amplitude:
            return False
        if now - self.extreme_time < self.settings.min_leg_seconds:
            self.clear_motion()
            return False

        self.phase = "settling"
        self.extreme, self.extreme_time = value, now
        if now - self.last_wave < self.settings.cooldown_seconds:
            return False
        self.last_wave = now
        self.count += 1
        return True
