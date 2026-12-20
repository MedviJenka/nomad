"""Frames from the simulated drone camera, read straight off Gazebo's transport (gz-transport 13).

Gazebo runs in the same container as the bridge, so no ROS bridge or video encoder is needed:
the camera sensor publishes raw ``gz.msgs.Image`` frames and we keep the newest one.
On a real drone this is the piece to swap for an RTSP/GStreamer reader.
"""
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional
import numpy as np
from src.functions.logger import Logger


log = Logger(name='camera')

# Set by the x500_patrol model (sim/models/x500_patrol); other camera models are found by DISCOVER_RE.
PATROL_TOPIC = '/patrol/camera/image'
DISCOVER_RE = re.compile(r'/image$')
DISCOVER_EVERY_S = 2.0
STALE_AFTER_S = 2.0

# gz.msgs.PixelFormatType values we can turn into BGR (OpenCV's channel order).
L_INT8, RGB_INT8, RGBA_INT8, BGRA_INT8, BGR_INT8 = 1, 3, 4, 5, 8
CHANNELS = {L_INT8: 1, RGB_INT8: 3, RGBA_INT8: 4, BGRA_INT8: 4, BGR_INT8: 3}


@dataclass(frozen=True)
class Frame:
    seq:   int
    t:     float       # time.time() when received
    image: np.ndarray  # H x W x 3, uint8, BGR


def to_bgr(width: int, height: int, step: int, pixel_format: int, data: bytes) -> np.ndarray:
    """Raw ``gz.msgs.Image`` pixels -> contiguous BGR array; raises ``ValueError`` on formats we can't read."""
    channels = CHANNELS.get(pixel_format)
    if channels is None:
        raise ValueError(f'unsupported pixel format {pixel_format}')
    step = step or width * channels
    if width <= 0 or height <= 0 or len(data) < step * height:
        raise ValueError(f'frame too short: {len(data)} bytes for {width}x{height}, step {step}')
    rows = np.frombuffer(data, dtype=np.uint8, count=step * height).reshape(height, step)
    pixels = rows[:, :width * channels].reshape(height, width, channels)
    if pixel_format == L_INT8:
        return np.ascontiguousarray(np.repeat(pixels, 3, axis=2))
    if pixel_format in (RGB_INT8, RGBA_INT8):
        return np.ascontiguousarray(pixels[:, :, 2::-1])  # RGB(A) -> BGR, alpha dropped
    return np.ascontiguousarray(pixels[:, :, :3])           # BGR / BGRA


def pick_topic(topics: list[str], preferred: str = PATROL_TOPIC) -> Optional[str]:
    """The patrol camera if it exists, else the first camera image topic (e.g. stock ``CAMERA=front``)."""
    if preferred in topics:
        return preferred
    candidates = sorted(topic for topic in topics if DISCOVER_RE.search(topic) and '/gui/' not in topic)
    return candidates[0] if candidates else None


class CameraService:
    """Keeps the newest frame; ``latest()`` is safe from any thread. Without Gazebo (e.g. tests on Windows) it stays offline."""

    def __init__(self, topic: str = PATROL_TOPIC) -> None:
        self._preferred = topic
        self._lock = threading.Lock()
        self._frame: Optional[Frame] = None
        self._seq = 0
        self._topic: Optional[str] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._node: Any = None
        self._bad_frames = 0

    @property
    def topic(self) -> Optional[str]:
        return self._topic

    def start(self) -> None:
        try:
            from gz.msgs10.image_pb2 import Image
            from gz.transport13 import Node
        except ImportError:
            log.fire('gz-transport not importable; camera disabled (run the bridge in the px4 container)', level='warning')
            return
        self._node = Node()
        self._thread = threading.Thread(target=self._discover, args=(Image,), name='camera-discover', daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._node is not None and self._topic is not None:
            self._node.unsubscribe(self._topic)

    def _discover(self, image_type: type) -> None:
        """Wait for the sim to publish a camera topic, then subscribe once; gz-transport reconnects on sim restarts."""
        while not self._stop.is_set():
            topic = pick_topic(self._node.topic_list(), self._preferred)
            if topic is not None and self._node.subscribe(image_type, topic, self._on_image):
                self._topic = topic
                log.fire('camera subscribed', topic=topic)
                return
            self._stop.wait(DISCOVER_EVERY_S)

    def _on_image(self, msg: Any) -> None:
        # gz-transport's thread: convert and hand over, nothing slow here.
        try:
            image = to_bgr(msg.width, msg.height, msg.step, msg.pixel_format_type, msg.data)
        except ValueError as error:
            self._bad_frames += 1
            if self._bad_frames in (1, 100, 1000):
                log.fire('dropping camera frame', level='warning', error=str(error), dropped=self._bad_frames)
            return
        with self._lock:
            self._seq += 1
            self._frame = Frame(seq=self._seq, t=time.time(), image=image)

    def latest(self) -> Optional[Frame]:
        """Newest frame, or ``None`` if none arrived in the last ``STALE_AFTER_S`` (sim stopped)."""
        with self._lock:
            frame = self._frame
        if frame is None or time.time() - frame.t > STALE_AFTER_S:
            return None
        return frame
