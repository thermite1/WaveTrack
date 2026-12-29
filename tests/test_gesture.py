"""Synthetic normalized motion sequences. No camera or model is required."""
import random
import unittest

from wavetrack.gesture import HandMotion, WaveCounter


class MotionSequence:
    def __init__(self, scale=.1, mode="slide", fps=30):
        self.counter = WaveCounter()
        self.time = 0.0
        self.position = 0.0
        self.scale, self.mode, self.fps = scale, mode, fps
        self.move(0, .23)

    def sample(self, position, valid=True):
        x = .5 + position * self.scale if self.mode == "slide" else .5
        angle = .62 * position if self.mode == "tilt" else 0.0
        self.time += 1 / self.fps
        return self.counter.update(HandMotion(x, x, .55, self.scale, angle, valid), self.time)

    def move(self, target, duration=.36, valid=True):
        steps = max(1, round(duration * self.fps))
        start = self.position
        for step in range(1, steps + 1):
            self.sample(start + (target - start) * step / steps, valid)
        self.position = target

    def cycle(self, peak=1.75, endpoint=0):
        self.move(peak)
        self.move(endpoint)
        self.move(endpoint, .13)


class WaveTests(unittest.TestCase):
    def test_complete_wave(self):
        sequence = MotionSequence()
        sequence.cycle()
        self.assertEqual(sequence.counter.count, 1)

    def test_consecutive_waves_at_continuous_reversals(self):
        sequence = MotionSequence()
        for _ in range(3):
            sequence.move(1.75)
            sequence.move(0)
        sequence.move(0, .2)
        self.assertEqual(sequence.counter.count, 3)

    def test_either_start_direction_for_translation_and_wrist_tilt(self):
        for mode in ("slide", "tilt"):
            for peak in (-1.75, 1.75):
                with self.subTest(mode=mode, peak=peak):
                    sequence = MotionSequence(mode=mode, fps=16)
                    sequence.cycle(peak)
                    self.assertEqual(sequence.counter.count, 1)
                    self.assertEqual(sequence.counter.mode, mode)

    def test_stationary_hand(self):
        sequence = MotionSequence()
        sequence.move(0, 4)
        self.assertEqual(sequence.counter.count, 0)

    def test_incomplete_return(self):
        sequence = MotionSequence()
        sequence.move(1.7)
        sequence.move(.75)
        sequence.move(.75, 2)
        self.assertEqual(sequence.counter.count, 0)

    def test_small_random_jitter(self):
        sequence = MotionSequence()
        random_source = random.Random(27)
        for _ in range(200):
            sequence.sample(random_source.uniform(-.18, .18))
        self.assertEqual(sequence.counter.count, 0)

    def test_rapid_direction_changes(self):
        sequence = MotionSequence(fps=60)
        for _ in range(9):
            sequence.move(2.2, .05)
            sequence.move(0, .05)
        self.assertEqual(sequence.counter.count, 0)

    def test_disappearing_hand_clears_partial_wave(self):
        sequence = MotionSequence()
        sequence.move(1.75)
        sequence.time += .03
        sequence.counter.update(None, sequence.time)
        sequence.move(0)
        sequence.move(0, .45)
        self.assertEqual(sequence.counter.count, 0)

    def test_invalid_palm_clears_partial_wave(self):
        sequence = MotionSequence()
        sequence.move(1.8)
        sequence.move(0, valid=False)
        sequence.move(0, .45)
        self.assertEqual(sequence.counter.count, 0)

    def test_hold_and_rebound_do_not_duplicate(self):
        sequence = MotionSequence()
        sequence.cycle()
        sequence.move(-.22, .22)
        sequence.move(.27, .22)
        sequence.move(0, .22)
        sequence.move(0, 1.5)
        self.assertEqual(sequence.counter.count, 1)

    def test_reset_clears_count_cooldown_and_partial_wave(self):
        sequence = MotionSequence()
        sequence.cycle()
        sequence.move(1.75)
        sequence.counter.reset()
        self.assertEqual(sequence.counter.count, 0)
        self.assertEqual(sequence.counter.phase, "ready")
        sequence.move(0)
        self.assertEqual(sequence.counter.count, 0)
        sequence.move(0, 1.5)
        sequence.cycle()
        self.assertEqual(sequence.counter.count, 1)

    def test_stalled_frame_timestamps_reset_partial_wave(self):
        sequence = MotionSequence()
        sequence.move(1.75)
        sequence.time += .55
        sequence.move(0)
        sequence.move(0, .45)
        self.assertEqual(sequence.counter.count, 0)

    def test_screen_scale_does_not_change_result(self):
        for scale in (.035, .14):
            with self.subTest(scale=scale):
                sequence = MotionSequence(scale=scale)
                sequence.cycle()
                self.assertEqual(sequence.counter.count, 1)

    def test_slow_drift_does_not_count(self):
        sequence = MotionSequence()
        sequence.move(1.8, 3)
        sequence.move(0, 3)
        self.assertEqual(sequence.counter.count, 0)

    def test_sensitivity_changes_amplitude(self):
        for sensitivity, expected in ((0, 0), (100, 1)):
            with self.subTest(sensitivity=sensitivity):
                sequence = MotionSequence()
                sequence.counter.sensitivity = sensitivity
                sequence.cycle(peak=.98)
                self.assertEqual(sequence.counter.count, expected)

    def test_coupled_translation_and_tilt_count_once(self):
        counter = WaveCounter()
        positions = [0.0] * 8
        positions += [step / 12 for step in range(1, 13)]
        positions += [step / 12 for step in range(11, -1, -1)]
        positions += [0.0] * 30
        for frame, position in enumerate(positions):
            wrist = .4 + .17 * position
            palm = wrist + .03 * position
            counter.update(HandMotion(wrist, palm, .55, .1, .85 * position, True), frame / 30)
        self.assertEqual(counter.count, 1)


if __name__ == "__main__":
    unittest.main()
