"""AI vision on the drone camera: YOLOX object detection, an annotated MJPEG stream and alerts.

Model: YOLOX-tiny (COCO, Apache-2.0, Megvii), run with OpenCV's DNN module on the CPU.
It is downloaded on first start into ``.models/`` and checked against a pinned SHA-256.
"""
import hashlib
import threading
import time
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Protocol
import cv2
import numpy as np
from src.functions.logger import Logger
from src.schemas import Box, Detection, GeoPoint, VisionEvent, VisionState
from src.services.camera import Frame


log = Logger(name='vision')

MODEL_URL    = 'https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx'
MODEL_SHA256 = '427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7'
MODEL_PATH   = Path(__file__).resolve().parents[2] / '.models' / 'yolox_tiny.onnx'
INPUT_SIZE   = 416
STRIDES      = (8, 16, 32)

MIN_SCORE   = 0.35
NMS_IOU     = 0.45
MAX_FPS     = 10
JPEG_QUALITY = 80
MAX_EVENTS  = 50

COCO_LABELS = (
    'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat', 'traffic light',
    'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat', 'dog', 'horse', 'sheep', 'cow',
    'elephant', 'bear', 'zebra', 'giraffe', 'backpack', 'umbrella', 'handbag', 'tie', 'suitcase', 'frisbee',
    'skis', 'snowboard', 'sports ball', 'kite', 'baseball bat', 'baseball glove', 'skateboard', 'surfboard',
    'tennis racket', 'bottle', 'wine glass', 'cup', 'fork', 'knife', 'spoon', 'bowl', 'banana', 'apple',
    'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake', 'chair', 'couch',
    'potted plant', 'bed', 'dining table', 'toilet', 'tv', 'laptop', 'mouse', 'remote', 'keyboard', 'cell phone',
    'microwave', 'oven', 'toaster', 'sink', 'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear',
    'hair drier', 'toothbrush',
)
# What a security patrol cares about; everything else the model sees is ignored.
WATCHED = frozenset({'person', 'bicycle', 'car', 'motorcycle', 'bus', 'truck'})
WATCHED_IDS = np.array([index for index, label in enumerate(COCO_LABELS) if label in WATCHED])

# Box colours (BGR): people stand out from vehicles.
PERSON_COLOR  = (0, 176, 255)
VEHICLE_COLOR = (240, 201, 76)


# --- model ----------------------------------------------------------------------

def ensure_model(path: Path = MODEL_PATH, url: str = MODEL_URL, sha256: str = MODEL_SHA256) -> Path:
    """Download the model once; refuse a file whose hash doesn't match (corrupt or tampered)."""
    if path.exists() and _sha256(path) == sha256:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix('.part')
    log.fire('downloading detection model', url=url)
    with urllib.request.urlopen(url, timeout=60) as response, partial.open('wb') as out:  # noqa: S310 (fixed https URL)
        while chunk := response.read(1 << 16):
            out.write(chunk)
    if (actual := _sha256(partial)) != sha256:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f'model checksum mismatch: expected {sha256}, got {actual}')
    partial.replace(path)
    return path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def letterbox(image: np.ndarray, size: int = INPUT_SIZE) -> tuple[np.ndarray, float]:
    """Resize keeping aspect ratio, pad bottom/right with grey (YOLOX's training layout). Returns NCHW float32 + scale."""
    height, width = image.shape[:2]
    ratio = min(size / height, size / width)
    resized = cv2.resize(image, (int(width * ratio), int(height * ratio)), interpolation=cv2.INTER_LINEAR)
    padded = np.full((size, size, 3), 114, dtype=np.uint8)
    padded[:resized.shape[0], :resized.shape[1]] = resized
    return padded.transpose(2, 0, 1)[np.newaxis].astype(np.float32), ratio


def _grids(size: int = INPUT_SIZE, strides: tuple[int, ...] = STRIDES) -> tuple[np.ndarray, np.ndarray]:
    cells, scale = [], []
    for stride in strides:
        n = size // stride
        xs, ys = np.meshgrid(np.arange(n), np.arange(n))
        cells.append(np.stack((xs, ys), axis=2).reshape(-1, 2))
        scale.append(np.full((n * n, 1), stride))
    return np.concatenate(cells).astype(np.float32), np.concatenate(scale).astype(np.float32)


def decode(raw: np.ndarray, ratio: float, width: int, height: int,
           min_score: float = MIN_SCORE, nms_iou: float = NMS_IOU) -> list[Detection]:
    """YOLOX head output (N x 85: cx, cy, w, h grid offsets, objectness, 80 class scores) -> watched detections."""
    cells, stride = _grids()
    if raw.shape[0] != cells.shape[0]:
        raise ValueError(f'expected {cells.shape[0]} predictions, got {raw.shape[0]}')
    centers = (raw[:, :2] + cells) * stride
    sizes = np.exp(np.clip(raw[:, 2:4], -10, 10)) * stride
    class_scores = raw[:, 5:][:, WATCHED_IDS] * raw[:, 4:5]
    best = class_scores.argmax(axis=1)
    scores = class_scores[np.arange(len(best)), best]
    keep = scores >= min_score
    if not keep.any():
        return []
    centers, sizes, scores, class_ids = centers[keep] / ratio, sizes[keep] / ratio, scores[keep], WATCHED_IDS[best[keep]]
    corners = centers - sizes / 2
    boxes = np.concatenate((corners, sizes), axis=1)
    picked = cv2.dnn.NMSBoxesBatched(boxes.tolist(), scores.tolist(), class_ids.tolist(), min_score, nms_iou)
    detections = []
    for index in np.asarray(picked, dtype=int).reshape(-1):
        x0, y0 = np.clip(corners[index], 0, (width, height))
        x1, y1 = np.clip(corners[index] + sizes[index], 0, (width, height))
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        detections.append(Detection(
            label=COCO_LABELS[class_ids[index]],
            score=round(float(min(scores[index], 1.0)), 3),
            box=Box(x=float(x0 / width), y=float(y0 / height), w=float((x1 - x0) / width), h=float((y1 - y0) / height)),
        ))
    return sorted(detections, key=lambda detection: -detection.score)


class Detector(Protocol):
    def detect(self, image: np.ndarray) -> list[Detection]: ...


class YoloxDetector:
    """Not thread-safe: one instance per worker thread."""

    def __init__(self, path: Path) -> None:
        self._net = cv2.dnn.readNetFromONNX(str(path))

    def detect(self, image: np.ndarray) -> list[Detection]:
        blob, ratio = letterbox(image)
        self._net.setInput(blob)
        raw = self._net.forward()[0]
        return decode(raw, ratio, width=image.shape[1], height=image.shape[0])


# --- alerts ---------------------------------------------------------------------

@dataclass
class AlertTracker:
    """Fire once when a watched class has been in view for ``confirm_frames`` frames in a row;
    fire again only after it was out of view for ``clear_after_s``. Stops single-frame flickers spamming alerts."""

    confirm_frames: int   = 2
    clear_after_s:  float = 10.0
    _streak:    dict[str, int]   = field(default_factory=dict)
    _last_seen: dict[str, float] = field(default_factory=dict)
    _active:    set[str]         = field(default_factory=set)

    def update(self, detections: list[Detection], now: float) -> list[tuple[str, float, int]]:
        """``(label, best score, count)`` for every class that just triggered."""
        in_view: dict[str, list[Detection]] = {}
        for detection in detections:
            in_view.setdefault(detection.label, []).append(detection)
        for label in list(self._active):
            if label not in in_view and now - self._last_seen[label] > self.clear_after_s:
                self._active.discard(label)
        for label in list(self._streak):
            if label not in in_view:
                self._streak[label] = 0
        fired = []
        for label, group in in_view.items():
            self._streak[label] = self._streak.get(label, 0) + 1
            self._last_seen[label] = now
            if self._streak[label] >= self.confirm_frames and label not in self._active:
                self._active.add(label)
                fired.append((label, max(d.score for d in group), len(group)))
        return fired


# --- rendering ------------------------------------------------------------------

def annotate(image: np.ndarray, detections: list[Detection]) -> np.ndarray:
    """Draw boxes and labels on a copy of the frame (so the MJPEG stream and snapshots show what the AI saw)."""
    out = image.copy()
    height, width = out.shape[:2]
    for detection in detections:
        color = PERSON_COLOR if detection.label == 'person' else VEHICLE_COLOR
        box = detection.box
        x0, y0 = int(box.x * width), int(box.y * height)
        x1, y1 = int((box.x + box.w) * width), int((box.y + box.h) * height)
        cv2.rectangle(out, (x0, y0), (x1, y1), color, 2)
        text = f'{detection.label} {detection.score:.0%}'
        (text_w, text_h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        top = max(y0 - text_h - 6, 0)
        cv2.rectangle(out, (x0, top), (x0 + text_w + 6, top + text_h + 6), color, -1)
        cv2.putText(out, text, (x0 + 3, top + text_h + 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (20, 20, 20), 1, cv2.LINE_AA)
    return out


def to_jpeg(image: np.ndarray, quality: int = JPEG_QUALITY) -> bytes:
    ok, encoded = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError('JPEG encoding failed')
    return encoded.tobytes()


# --- service --------------------------------------------------------------------

FrameSource = Callable[[], Optional[Frame]]
PositionSource = Callable[[], Optional[tuple[GeoPoint, float]]]


@dataclass(frozen=True)
class _Alert:
    event:    VisionEvent
    snapshot: bytes


class VisionService:
    """One worker thread: newest frame -> detect -> annotate -> JPEG, at up to ``MAX_FPS``.
    Getters are safe from any thread; the stream keeps working (without boxes) if the model can't load."""

    def __init__(self, frames: FrameSource, position: PositionSource,
                 load_detector: Optional[Callable[[], Detector]] = None) -> None:
        self._frames = frames
        self._position = position
        self._load_detector = load_detector or (lambda: YoloxDetector(ensure_model()))
        self._detector: Optional[Detector] = None
        self._tracker = AlertTracker()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._jpeg: Optional[bytes] = None
        self._jpeg_seq = 0
        self._detections: list[Detection] = []
        self._fps = 0.0
        self._alerts: deque[_Alert] = deque(maxlen=MAX_EVENTS)
        self._next_id = 1

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name='vision', daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    # --- worker --------------------------------------------------------------

    def _run(self) -> None:
        try:
            self._detector = self._load_detector()
            log.fire('detector ready')
        except Exception as error:  # noqa: BLE001 (no network, bad file...: keep streaming video without AI)
            log.fire('detector unavailable; streaming video without detection', level='error', error=str(error))
        last_seq = -1
        while not self._stop.is_set():
            started = time.monotonic()
            frame = self._frames()
            if frame is not None and frame.seq != last_seq:
                last_seq = frame.seq
                try:
                    self.process(frame)
                except Exception as error:  # noqa: BLE001 (one bad frame must not kill the worker)
                    log.fire('frame processing failed', level='error', error=str(error), _exc_info=True)
                elapsed = time.monotonic() - started
                self._fps = 0.8 * self._fps + 0.2 * (1 / max(elapsed, 1 / MAX_FPS))
            elif frame is None:
                self._fps = 0.0
            self._stop.wait(max(1 / MAX_FPS - (time.monotonic() - started), 0.005))

    def process(self, frame: Frame) -> None:
        """Run one frame through the pipeline (public so tests can drive it without the thread)."""
        detections = self._detector.detect(frame.image) if self._detector is not None else []
        jpeg = to_jpeg(annotate(frame.image, detections))
        fired = self._tracker.update(detections, now=frame.t)
        located = self._position() if fired else None
        with self._lock:
            self._jpeg, self._jpeg_seq, self._detections = jpeg, self._jpeg_seq + 1, detections
            for label, score, count in fired:
                event = VisionEvent(
                    id=self._next_id, t=int(frame.t * 1000), label=label, score=score, count=count,
                    position=located[0] if located else None, alt_m=round(located[1], 1) if located else None,
                )
                self._next_id += 1
                self._alerts.append(_Alert(event=event, snapshot=jpeg))
                log.fire('alert', label=label, score=score, count=count)

    # --- state ---------------------------------------------------------------

    def state(self) -> VisionState:
        online = self._frames() is not None
        with self._lock:
            return VisionState(
                t=int(time.time() * 1000),
                camera_online=online,
                detector_ready=self._detector is not None,
                fps=round(self._fps, 1) if online else 0.0,
                detections=self._detections if online else [],
                last_event_id=self._alerts[-1].event.id if self._alerts else None,
            )

    def jpeg(self) -> tuple[int, Optional[bytes]]:
        """``(sequence, annotated frame)``; the sequence changes with every processed frame."""
        with self._lock:
            return self._jpeg_seq, self._jpeg

    def events(self) -> list[VisionEvent]:
        """Newest first."""
        with self._lock:
            return [alert.event for alert in reversed(self._alerts)]

    def snapshot(self, event_id: int) -> Optional[bytes]:
        with self._lock:
            return next((alert.snapshot for alert in self._alerts if alert.event.id == event_id), None)
