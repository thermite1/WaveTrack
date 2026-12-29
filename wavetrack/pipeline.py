"""One producer and a latest-JPEG slot shared by every viewer."""
from collections import deque
from contextlib import suppress
import logging
from threading import Condition, Event, Thread
from time import monotonic

import cv2
import psutil

from .camera import CameraError, open_camera, valid_frame
from .effects import HandEffects
from .gesture import WaveCounter
from .landmarks import Landmarker

LOG = logging.getLogger(__name__)


def temperature():
    try:
        sensors = psutil.sensors_temperatures()
    except (AttributeError, OSError, NotImplementedError):
        return None
    for name in ("cpu_thermal", "coretemp", "k10temp", "soc_thermal"):
        matches = [item.current for item in sensors.get(name, []) if item.current is not None]
        if matches:
            return round(max(matches), 1)
    return None


class Pipeline:
    def __init__(self, config, model):
        self.config, self.model = config, model
        self.condition = Condition()
        self.stop_event = Event()
        self.worker = Thread(target=self.run, name="camera-inference", daemon=True)
        self.counter = WaveCounter(config.gesture)
        self.effects = HandEffects()
        self.running = True
        self.started = monotonic()
        self.revision = 0
        self.wave_event = 0
        self.frame = None
        self.frame_seq = 0
        self.readings = {
            "camera": "connecting", "backend": None, "error": None,
            "resolution": None, "fps": None, "cpu": None, "ram": None, "temperature": None,
            "hand": False, "palm": False, "landmarks": 0, "handedness": None,
            "handedness_score": None, "hand_pose": None,
        }

    def start(self):
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        with self.condition:
            self.condition.notify_all()
        self.worker.join(timeout=6)
        if self.worker.is_alive():
            LOG.warning("Camera driver is still blocked during shutdown")

    def status(self):
        with self.condition:
            return self._status()

    def _status(self):
        return {
            **self.readings,
            "running": self.running,
            "elapsed": int(monotonic() - self.started),
            "count": self.counter.count,
            "wave_event": self.wave_event,
            "sensitivity": self.counter.sensitivity,
            "phase": self.counter.phase,
            "direction": self.counter.direction,
            "mode": self.counter.mode,
            "mirrored": self.config.camera.mirror,
        }

    def control(self, action, value=None):
        with self.condition:
            if action == "reset":
                self.counter.reset()
                self.started = monotonic()
            elif action == "sensitivity":
                self.counter.sensitivity = value
                self.counter.clear_motion()
            else:
                running = action == "start"
                if running == self.running:
                    return self._status()
                self.running = running
                self.counter.clear_motion()
            self.revision += 1
            return self._status()

    def stream(self):
        sequence = -1
        while not self.stop_event.is_set():
            with self.condition:
                self.condition.wait_for(
                    lambda: self.stop_event.is_set()
                    or (self.frame is not None and self.frame_seq != sequence),
                    timeout=2,
                )
                if self.stop_event.is_set():
                    return
                if sequence == self.frame_seq:
                    return
                sequence, frame = self.frame_seq, self.frame
            if frame is None:
                return
            yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                   + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")

    def machine_stats(self):
        with self.condition:
            self.readings.update(cpu=psutil.cpu_percent(), ram=psutil.virtual_memory().percent,
                                 temperature=temperature())

    def offline(self, status, error):
        self.effects.clear()
        with self.condition:
            self.counter.clear_motion()
            self.frame = None
            self.frame_seq += 1
            self.readings.update(camera=status, error=error, backend=None, resolution=None,
                                 fps=None, hand=False, palm=False, landmarks=0,
                                 handedness=None, handedness_score=None, hand_pose=None)
            self.condition.notify_all()

    def run(self):
        landmarker = None
        try:
            self.machine_stats()
            landmarker = Landmarker(self.model, self.config.processing.width)
            self._capture_loop(landmarker)
        except Exception:
            LOG.exception("Inference pipeline stopped")
            self.offline("error", "Vision pipeline stopped. See the application log.")
        finally:
            if landmarker is not None:
                landmarker.close()

    def _capture_loop(self, landmarker):
        processing = self.config.processing
        interval = 1 / min(processing.fps, self.config.camera.fps)
        mirror = self.config.camera.mirror
        while not self.stop_event.is_set():
            camera = None
            times = deque(maxlen=120)
            try:
                camera, frame = open_camera(self.config.camera)
                LOG.info("Connected to %s at %dx%d", camera.name, frame.shape[1], frame.shape[0])
                failures = 0
                next_stats = 0.0
                while not self.stop_event.is_set():
                    tick = monotonic()
                    if not valid_frame(frame):
                        failures += 1
                        if failures == 1:
                            self.offline("reconnecting", "Camera returned an invalid frame.")
                        if failures >= 4:
                            raise CameraError(f"{camera.name} stopped returning valid frames.")
                    else:
                        failures = 0
                        self._process(frame, tick, times, camera.name, landmarker, mirror)
                    if tick >= next_stats:
                        self.machine_stats()
                        next_stats = tick + 1
                    if self.stop_event.wait(max(0.0, interval - (monotonic() - tick))):
                        break
                    try:
                        frame = camera.read()
                    except Exception as exc:
                        raise CameraError(str(exc)) from exc
            except CameraError as exc:
                LOG.warning("Camera unavailable: %s", exc)
                self.offline("reconnecting", str(exc))
            finally:
                if camera is not None:
                    with suppress(Exception):
                        camera.close()
            self.machine_stats()
            self.stop_event.wait(2)

    def _process(self, frame, tick, times, backend, landmarker, mirror):
        with self.condition:
            revision = self.revision
        hand = landmarker.detect(frame, tick, mirror)
        with self.condition:
            if revision != self.revision:
                return
            if self.running and self.counter.update(hand.motion if hand else None, tick):
                self.wave_event += 1
                LOG.info("Wave %d (%s)", self.counter.count, self.counter.mode)
            wave_at = self.counter.last_wave
        if mirror:
            frame = cv2.flip(frame, 1)
        visible_pose = self.effects.render(frame, hand, tick, wave_at)
        self._publish(
            frame, tick, times, backend, revision,
            hand=hand is not None, palm=hand.motion.open_palm if hand else False,
            landmarks=len(hand.landmarks) if hand else 0,
            handedness=hand.handedness if hand else None,
            handedness_score=hand.handedness_score if hand else None,
            hand_pose=visible_pose,
        )

    def _publish(self, frame, tick, times, backend, revision, **readings):
        success, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY,
                                                   self.config.processing.jpeg_quality])
        times.append(tick)
        while len(times) > 1 and tick - times[0] > 2:
            times.popleft()
        fps = round((len(times) - 1) / (tick - times[0]), 1) if len(times) > 1 else None
        height, width = frame.shape[:2]
        with self.condition:
            if revision != self.revision:
                return
            self.readings.update(
                camera="connected", error=None, backend=backend, resolution=[width, height],
                fps=fps, **readings,
            )
            if success:
                self.frame = jpeg.tobytes()
                self.frame_seq += 1
                self.condition.notify_all()
