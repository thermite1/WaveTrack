"""MediaPipe adapter, geometric open-palm check, and OpenCV overlay."""
from dataclasses import dataclass
from hashlib import sha256
from math import atan2, dist
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.request import urlopen

import cv2
import mediapipe as mp
import numpy as np

from .config import ROOT
from .gesture import HandMotion

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
MODEL_PATH = ROOT / "models" / "hand_landmarker.task"
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
)


def model_path() -> Path:
    if MODEL_PATH.is_file() and sha256(MODEL_PATH.read_bytes()).hexdigest() == MODEL_SHA256:
        return MODEL_PATH
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(MODEL_URL, timeout=30) as response:
        model = response.read(10_000_000)
    if sha256(model).hexdigest() != MODEL_SHA256:
        raise RuntimeError("Official hand landmarker model checksum did not match")
    with NamedTemporaryFile(dir=MODEL_PATH.parent, suffix=".part", delete=False) as output:
        temp_path = Path(output.name)
        output.write(model)
    try:
        temp_path.replace(MODEL_PATH)
    finally:
        temp_path.unlink(missing_ok=True)
    return MODEL_PATH


@dataclass(frozen=True)
class Detection:
    motion: HandMotion
    landmarks: list
    handedness: str | None
    handedness_score: float | None
    pose: Literal["middle_finger", "rabia"] | None = None


def tucked_thumb(fingers) -> bool:
    wrist, index, middle, little, thumb = fingers[[0, 5, 9, 17, 4]]
    span = index - little
    span_squared = span @ span
    if span_squared < 1e-10:
        return False
    axis = middle - wrist
    axis -= (axis @ span / span_squared) * span
    axis_squared = axis @ axis
    if axis_squared < 1e-10:
        return False
    across = (thumb - little) @ span / span_squared
    along = (thumb - wrist) @ axis / axis_squared
    # The thumb tip lies on the palm, inside the index side and below the knuckles.
    return -.05 <= across <= .96 and .06 <= along <= 1.13


def analyze_hand(points, world_points=None):
    # Image points have isotropic x/y units. Use 3D finger geometry if available.
    position = points[:, :2]
    wrist, middle = position[0], position[9]
    palm = position[[0, 5, 9, 13, 17]].mean(axis=0)
    axis = middle - wrist
    size = float(np.linalg.norm(position[[5, 9, 13, 17]] - wrist, axis=1).mean())
    fingers = points if world_points is None else world_points
    extended, folded = [], []
    for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)):
        upper = fingers[pip] - fingers[mcp]
        lower = fingers[tip] - fingers[pip]
        lengths = np.linalg.norm(upper) * np.linalg.norm(lower)
        alignment = upper @ lower
        tip_reach, joint_reach = dist(fingers[tip], fingers[0]), dist(fingers[pip], fingers[0])
        if lengths > 1e-10 and alignment > .50 * lengths and tip_reach > 1.10 * joint_reach:
            extended.append(mcp)
        elif lengths > 1e-10 and (alignment < .15 * lengths or tip_reach < .97 * joint_reach):
            folded.append(mcp)
    angle = atan2(float(axis[0]), -float(axis[1]))
    open_palm = len(extended) >= 3 and size >= .018 and abs(angle) <= 1.55
    pose = None
    if size >= .018:
        if extended == [9] and len(folded) == 3:
            pose = "middle_finger"
        elif len(extended) == 4 and abs(angle) < .85 and tucked_thumb(fingers):
            pose = "rabia"
    motion = HandMotion(float(wrist[0]), float(palm[0]), float(palm[1]), size, angle, open_palm)
    return motion, pose


class Landmarker:
    def __init__(self, model: Path, detection_width: int):
        vision = mp.tasks.vision
        self.task = vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=.55,
                min_hand_presence_confidence=.5,
                min_tracking_confidence=.5,
            )
        )
        self.width = detection_width
        self.timestamp = -1

    def detect(self, bgr, time_seconds: float, mirror: bool) -> Detection | None:
        height, width = bgr.shape[:2]
        frame = bgr
        if width > self.width:
            frame = cv2.resize(bgr, (self.width, max(1, round(height * self.width / width))),
                               interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        self.timestamp = max(self.timestamp + 1, int(time_seconds * 1000))
        result = self.task.detect_for_video(image, self.timestamp)
        if not result.hand_landmarks:
            return None

        # Inference uses the original camera orientation. Mirror the landmarks
        # and motion afterward so directions match the actual preview.
        landmarks = [(1 - p.x if mirror else p.x, p.y) for p in result.hand_landmarks[0]]
        points = np.array([(x, y * height / width) for x, y in landmarks])
        world = None
        if result.hand_world_landmarks:
            world = np.array([(p.x, p.y, p.z) for p in result.hand_world_landmarks[0]])
        label = result.handedness[0][0] if result.handedness and result.handedness[0] else None
        motion, pose = analyze_hand(points, world)
        return Detection(motion, landmarks, label.category_name if label else None,
                         label.score if label else None, pose)

    def close(self):
        self.task.close()


def draw_overlay(frame, hand: Detection):
    height, width = frame.shape[:2]
    points = [(round(x * width), round(y * height)) for x, y in hand.landmarks]
    accent = (166, 255, 173) if hand.motion.open_palm else (135, 215, 255)
    for start, end in CONNECTIONS:
        cv2.line(frame, points[start], points[end], (22, 27, 26), 5, cv2.LINE_AA)
        cv2.line(frame, points[start], points[end], accent, 2, cv2.LINE_AA)
    for index, point in enumerate(points):
        cv2.circle(frame, point, 5 if index == 0 else 4, (20, 27, 26), -1, cv2.LINE_AA)
        cv2.circle(frame, point, 3 if index == 0 else 2, (245, 255, 249), -1, cv2.LINE_AA)
