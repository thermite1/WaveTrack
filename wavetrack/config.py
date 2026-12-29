from dataclasses import dataclass, field, fields
from ipaddress import IPv4Network
from pathlib import Path
import tomllib
from typing import get_type_hints

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Server:
    host: str = "127.0.0.1"
    port: int = 8000
    lan_network: str = ""
    lan_port: int = 8001


@dataclass(frozen=True)
class Camera:
    backend: str = "auto"
    index: int = 0
    width: int = 640
    height: int = 480
    fps: int = 30
    mirror: bool = True
    fourcc: str = ""


@dataclass(frozen=True)
class Processing:
    width: int = 480
    fps: int = 24
    jpeg_quality: int = 80


@dataclass(frozen=True)
class Gesture:
    sensitivity: int = 50
    smoothing_seconds: float = 0.045
    min_leg_seconds: float = 0.12
    max_leg_seconds: float = 1.15
    max_gap_seconds: float = 0.24
    cooldown_seconds: float = 0.22


@dataclass(frozen=True)
class Config:
    server: Server = field(default_factory=Server)
    camera: Camera = field(default_factory=Camera)
    processing: Processing = field(default_factory=Processing)
    gesture: Gesture = field(default_factory=Gesture)


def load(path: Path) -> Config:
    with path.open("rb") as source:
        raw = tomllib.load(source)
    sections = get_type_hints(Config)
    if raw.keys() - sections.keys():
        raise ValueError("Unknown configuration section: " + ", ".join(raw.keys() - sections.keys()))
    values = {}
    for name, cls in sections.items():
        entries = raw.get(name, {})
        if not isinstance(entries, dict):
            raise ValueError(f"{name} must be a TOML table")
        types = {item.name: item.type for item in fields(cls)}
        for key, value in entries.items():
            allowed = (float, int) if types.get(key) is float else (types.get(key),)
            if type(value) not in allowed:
                raise ValueError(f"Unknown setting or incorrect type: {name}.{key}")
        values[name] = cls(**entries)
    config = Config(**values)
    c, p, g, s = config.camera, config.processing, config.gesture, config.server
    if c.backend not in ("auto", "usb", "picamera2") or c.index < 0:
        raise ValueError("Select auto, usb, or picamera2 and a nonnegative camera index")
    if not (160 <= c.width <= 3840 and 120 <= c.height <= 2160 and 1 <= c.fps <= 120):
        raise ValueError("Camera resolution or frame rate is out of range")
    if c.fourcc and not (len(c.fourcc) == 4 and c.fourcc.isascii() and c.fourcc.isprintable()):
        raise ValueError("Camera fourcc must be empty or a four-character ASCII code")
    if not (160 <= p.width <= 1920 and 1 <= p.fps <= 120 and 1 <= p.jpeg_quality <= 100):
        raise ValueError("Processing width, frame rate, or JPEG quality is out of range")
    if not (0 <= g.sensitivity <= 100 and 0 < g.smoothing_seconds <= .5
            and 0 < g.min_leg_seconds < g.max_leg_seconds <= 10
            and .05 <= g.max_gap_seconds <= 2 and 0 <= g.cooldown_seconds <= 2):
        raise ValueError("Gesture timing or sensitivity is out of range")
    if not s.host or not 1 <= s.port <= 65535:
        raise ValueError("Invalid HTTP host or port")
    if s.lan_network:
        if s.lan_network != "auto":
            network = IPv4Network(s.lan_network)
            if not network.is_private or network.prefixlen < 16:
                raise ValueError("The LAN network must be a private IPv4 subnet")
        if s.host not in ("127.0.0.1", "localhost", "::1") or not 1 <= s.lan_port <= 65535 or s.port == s.lan_port:
            raise ValueError("The LAN listener requires a distinct port and a loopback primary listener")
    return config
