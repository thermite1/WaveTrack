"""Synthetic hand geometry and frame buffers for regression tests."""
import unittest
from collections import deque
from dataclasses import replace
from unittest.mock import Mock

import cv2
import numpy as np

from wavetrack.config import Config
from wavetrack.effects import HandEffects
from wavetrack.landmarks import Detection, analyze_hand
from wavetrack.pipeline import Pipeline


def synthetic_hand(straight=(5, 9, 13, 17), thumb_tucked=False, mirror=False):
    points = np.zeros((21, 2))
    points[0] = .49, .71
    for mcp, x in ((5, .57), (9, .51), (13, .45), (17, .39)):
        if mcp in straight:
            points[mcp:mcp + 4] = ((x, .55), (x, .47), (x, .42), (x, .36))
        else:
            points[mcp:mcp + 4] = ((x, .55), (x, .49), (x, .55), (x, .60))
    points[1:5] = ((.55, .65), (.61, .62), (.62, .59), (.51 if thumb_tucked else .69, .58))
    if mirror:
        points[:, 0] = 1 - points[:, 0]
    motion, pose = analyze_hand(points)
    return Detection(motion, points.tolist(), None, None, pose)


class HandPoseTests(unittest.TestCase):
    def test_rabia_requires_four_fingers_and_a_tucked_thumb(self):
        for mirror in (False, True):
            with self.subTest(mirror=mirror):
                self.assertEqual(synthetic_hand(thumb_tucked=True, mirror=mirror).pose, "rabia")
                self.assertIsNone(synthetic_hand(mirror=mirror).pose)
                self.assertIsNone(synthetic_hand((5, 9, 13), thumb_tucked=True, mirror=mirror).pose)
        self.assertTrue(synthetic_hand().motion.open_palm)

    def test_middle_finger_requires_the_other_fingers_folded(self):
        for mirror in (False, True):
            with self.subTest(mirror=mirror):
                hand = synthetic_hand((9,), mirror=mirror)
                self.assertEqual(hand.pose, "middle_finger")
                self.assertFalse(hand.motion.open_palm)
        self.assertIsNone(synthetic_hand(()).pose)
        self.assertIsNone(synthetic_hand((5, 9)).pose)

    def test_middle_finger_obscures_the_hand_before_stream_encoding(self):
        effects = HandEffects()
        hand = synthetic_hand((9,))
        pattern = np.indices((240, 320)).sum(axis=0) % 2
        original = np.repeat((pattern * 255).astype(np.uint8)[..., None], 3, axis=2)
        frame = original.copy()
        self.assertEqual(effects.render(frame, hand, 1.0, float("-inf")), "middle_finger")
        self.assertLess(frame[95:145, 130:180].std(), 15)
        np.testing.assert_array_equal(frame[:20], original[:20])
        self.assertEqual(effects.render(original.copy(), None, 1.1, float("-inf")), "middle_finger")
        self.assertIsNone(effects.render(original.copy(), None, 1.3, float("-inf")))

    def test_rabia_shows_the_packaged_portrait_only_after_a_short_hold(self):
        effects = HandEffects()
        hand = synthetic_hand(thumb_tucked=True)
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        self.assertIsNone(effects.render(frame.copy(), hand, 1, float("-inf")))
        self.assertEqual(effects.render(frame, hand, 1.15, float("-inf")), "rabia")
        self.assertGreater(frame[20:60, 260:300].std(), 5)
        self.assertIsNone(effects.render(frame.copy(), synthetic_hand(), 1.36, float("-inf")))

    def test_hitmarker_renders_by_the_hand_then_expires_or_resets(self):
        effects = HandEffects()
        hand = synthetic_hand()
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        effects.render(frame, hand, 1, 1)
        self.assertGreater(frame[80:145, 237:280].max(), 0)
        self.assertEqual(effects.render(frame.copy(), None, 1.4, 1), None)
        expired = np.zeros_like(frame)
        effects.render(expired, None, 1.9, 1)
        self.assertFalse(expired.any())
        effects.render(frame, hand, 2, 2)
        cleared = np.zeros_like(frame)
        effects.render(cleared, None, 2.1, float("-inf"))
        self.assertFalse(cleared.any())

    def test_counted_wave_puts_the_marker_in_the_same_encoded_frame(self):
        hand = synthetic_hand()
        pipeline = Pipeline(Config(), None)
        landmarker = Mock()
        times = deque()
        travel = [0.0] * 8 + np.linspace(0, .25, 13).tolist()
        travel += np.linspace(.25, 0, 13).tolist() + [0.0] * 6
        for index, offset in enumerate(travel):
            motion = replace(hand.motion, wrist_x=hand.motion.wrist_x + offset,
                             palm_x=hand.motion.palm_x + offset)
            landmarker.detect.return_value = replace(
                hand, motion=motion, landmarks=[(x + offset, y) for x, y in hand.landmarks])
            frame = np.zeros((240, 320, 3), dtype=np.uint8)
            pipeline._process(frame, index / 30, times, "Test", landmarker, False)
            if pipeline.status()["wave_event"] == 1:
                break
        self.assertEqual(pipeline.status()["count"], 1)
        decoded = cv2.imdecode(np.frombuffer(pipeline.frame, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertGreater(decoded[70:150, 240:300].max(), 100)
