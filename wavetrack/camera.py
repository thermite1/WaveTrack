"""Camera adapters. All return BGR frames in OpenCV channel order."""
from contextlib import suppress
from pathlib import Path
import platform

import cv2

from .config import Camera


class CameraError(RuntimeError):
    pass


class UsbCamera:
    def __init__(self, settings: Camera, driver: int, name: str):
        self.name = name
        self.capture = cv2.VideoCapture(settings.index, driver)
        try:
            if not self.capture.isOpened():
                raise CameraError(f"{name} could not open camera index {settings.index}")
            if settings.fourcc and not self.capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*settings.fourcc)):
                raise CameraError(f"{name} did not accept pixel format {settings.fourcc!r}")
            self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, settings.width)
            self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.height)
            self.capture.set(cv2.CAP_PROP_FPS, settings.fps)
            self.capture.set(cv2.CAP_PROP_BUFFERSIZE, 2 if driver == cv2.CAP_V4L2 else 1)
        except Exception:
            self.close()
            raise

    def read(self):
        ok, frame = self.capture.read()
        return frame if ok else None

    def close(self):
        self.capture.release()


class Picamera:
    name = "Picamera2 (CSI)"

    def __init__(self, settings: Camera):
        try:
            from picamera2 import Picamera2
        except ImportError as exc:
            raise CameraError("Picamera2 is unavailable. See the Raspberry Pi setup instructions.") from exc

        self.camera = Picamera2(settings.index)
        try:
            self.camera.configure(self.camera.create_video_configuration(
                main={"size": (settings.width, settings.height), "format": "RGB888"},
                controls={"FrameRate": float(settings.fps)},
                buffer_count=3,
            ))
            self.camera.start()
        except Exception:
            self.close()
            raise

    def read(self):
        job = self.camera.capture_array(wait=False)
        return self.camera.wait(job, timeout=2.0)

    def close(self):
        try:
            self.camera.stop()
        finally:
            self.camera.close()


def is_pi() -> bool:
    try:
        return b"raspberrypi" in Path("/proc/device-tree/compatible").read_bytes()
    except OSError:
        return False


def valid_frame(frame) -> bool:
    return frame is not None and frame.size > 0 and frame.ndim == 3 and frame.shape[2] == 3


def open_camera(settings: Camera):
    system = platform.system()
    if settings.backend == "picamera2" and system != "Linux":
        raise CameraError("Picamera2 requires Raspberry Pi OS. Select the USB backend on Windows.")
    drivers = []
    if settings.backend == "picamera2" or (settings.backend == "auto" and system == "Linux" and is_pi()):
        drivers.append(lambda: Picamera(settings))
    if settings.backend != "picamera2":
        if system == "Windows":
            drivers.extend([
                lambda: UsbCamera(settings, cv2.CAP_DSHOW, "USB (DirectShow)"),
                lambda: UsbCamera(settings, cv2.CAP_MSMF, "USB (Media Foundation)"),
            ])
        else:
            drivers.append(lambda: UsbCamera(settings, cv2.CAP_V4L2, "USB (V4L2)"))
    errors = []
    for create in drivers:
        camera = None
        try:
            camera = create()
            for _ in range(3):
                frame = camera.read()
                if valid_frame(frame):
                    return camera, frame
            raise CameraError(f"{camera.name} did not return a valid frame")
        except Exception as exc:
            errors.append(str(exc))
            if camera is not None:
                with suppress(Exception):
                    camera.close()
    raise CameraError(" / ".join(errors))
