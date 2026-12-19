"""Camera frames, YOLOX decoding, alerts and the vision API, without Gazebo or the real model. Run with ``just test``."""
import hashlib
import math
from pathlib import Path
from typing import Optional
import numpy as np
import pytest
from fastapi.testclient import TestClient
from settings import Config
from src.api.app import app
from src.schemas import Box, Detection, GeoPoint
from src.services.camera import BGR_INT8, L_INT8, RGB_INT8, RGBA_INT8, Frame, pick_topic, to_bgr
from src.services.vision import COCO_LABELS, INPUT_SIZE, AlertTracker, VisionService, decode, ensure_model


API = f'/api/{Config.API_VERSION}'
HOME = GeoPoint(lat=47.397742, lon=8.545594)


# --- camera frames --------------------------------------------------------------

def test_rgb_frame_becomes_bgr() -> None:
    data = bytes([10, 20, 30] * 4)  # 2x2 pixels of R=10 G=20 B=30
    image = to_bgr(2, 2, 6, RGB_INT8, data)
    assert image.shape == (2, 2, 3)
    assert image[0, 0].tolist() == [30, 20, 10]


def test_row_padding_and_alpha_are_dropped() -> None:
    row = bytes([1, 2, 3, 255]) + b'\x00\x00'  # 1 RGBA pixel + 2 bytes of row padding
    image = to_bgr(1, 2, 6, RGBA_INT8, row * 2)
    assert image.shape == (2, 1, 3)
    assert image[1, 0].tolist() == [3, 2, 1]


def test_grey_and_bgr_formats() -> None:
    assert to_bgr(1, 1, 0, L_INT8, b'\x07')[0, 0].tolist() == [7, 7, 7]
    assert to_bgr(1, 1, 0, BGR_INT8, b'\x01\x02\x03')[0, 0].tolist() == [1, 2, 3]


@pytest.mark.parametrize('width, height, pixel_format, data', [
    (2, 2, RGB_INT8, b'\x00' * 5),  # too short
    (1, 1, 99, b'\x00' * 3),        # unknown format
    (0, 1, RGB_INT8, b''),          # empty
])
def test_bad_frames_raise(width: int, height: int, pixel_format: int, data: bytes) -> None:
    with pytest.raises(ValueError):
        to_bgr(width, height, 0, pixel_format, data)


def test_topic_choice() -> None:
    stock = '/world/default/model/x500_mono_cam_0/link/camera_link/sensor/imager/image'
    assert pick_topic(['/clock', stock, '/patrol/camera/image']) == '/patrol/camera/image'
    assert pick_topic(['/clock', '/gui/camera/image', stock]) == stock
    assert pick_topic(['/clock', '/world/default/stats']) is None


# --- YOLOX decoding -------------------------------------------------------------

STRIDE32_OFFSET = (INPUT_SIZE // 8) ** 2 + (INPUT_SIZE // 16) ** 2  # first stride-32 prediction


def prediction(raw: np.ndarray, col: int, row: int, label: str, score: float, size_cells: float = 2.0) -> None:
    """Put one box centred in stride-32 cell (col, row), ``size_cells`` cells wide/high."""
    index = STRIDE32_OFFSET + row * (INPUT_SIZE // 32) + col
    raw[index, :2] = 0.5
    raw[index, 2:4] = math.log(size_cells)
    raw[index, 4] = 1.0
    raw[index, 5 + COCO_LABELS.index(label)] = score


def empty_raw() -> np.ndarray:
    return np.zeros((STRIDE32_OFFSET + (INPUT_SIZE // 32) ** 2, 85), dtype=np.float32)


def test_decode_maps_back_to_the_original_frame() -> None:
    raw = empty_raw()
    prediction(raw, col=5, row=6, label='person', score=0.9)
    ratio = INPUT_SIZE / 640  # 640x480 frame letterboxed into 416x416
    [detection] = decode(raw, ratio, width=640, height=480)
    assert detection.label == 'person'
    assert detection.score == pytest.approx(0.9)
    size = 64 / ratio
    assert detection.box.x == pytest.approx((5.5 * 32 / ratio - size / 2) / 640, abs=1e-4)
    assert detection.box.y == pytest.approx((6.5 * 32 / ratio - size / 2) / 480, abs=1e-4)
    assert detection.box.w == pytest.approx(size / 640, abs=1e-4)


def test_decode_ignores_unwatched_classes_and_low_scores() -> None:
    raw = empty_raw()
    prediction(raw, col=2, row=2, label='dog', score=0.95)
    prediction(raw, col=8, row=8, label='car', score=0.2)
    assert decode(raw, 1.0, width=416, height=416) == []


def test_decode_suppresses_overlapping_duplicates() -> None:
    raw = empty_raw()
    prediction(raw, col=5, row=5, label='car', score=0.9, size_cells=3)
    prediction(raw, col=6, row=5, label='car', score=0.6, size_cells=3)   # heavy overlap -> dropped
    prediction(raw, col=6, row=5, label='person', score=0.7, size_cells=1)  # other class -> kept
    labels = [(d.label, d.score) for d in decode(raw, 1.0, width=416, height=416)]
    assert labels == [('car', pytest.approx(0.9)), ('person', pytest.approx(0.7))]


def test_decode_rejects_wrong_model_output() -> None:
    with pytest.raises(ValueError):
        decode(np.zeros((10, 85), dtype=np.float32), 1.0, 416, 416)


# --- alerts ---------------------------------------------------------------------

def det(label: str, score: float = 0.8) -> Detection:
    return Detection(label=label, score=score, box=Box(x=0.1, y=0.1, w=0.2, h=0.2))


def test_alert_needs_consecutive_frames_then_fires_once() -> None:
    tracker = AlertTracker(confirm_frames=2, clear_after_s=10)
    assert tracker.update([det('person')], now=0) == []
    assert tracker.update([det('person', 0.6), det('person', 0.9)], now=0.1) == [('person', 0.9, 2)]
    assert tracker.update([det('person')], now=0.2) == []


def test_single_frame_flicker_never_fires() -> None:
    tracker = AlertTracker(confirm_frames=2)
    for t in range(5):
        assert tracker.update([det('car')] if t % 2 == 0 else [], now=t) == []


def test_alert_rearms_after_object_left_view() -> None:
    tracker = AlertTracker(confirm_frames=1, clear_after_s=10)
    assert tracker.update([det('car')], now=0) == [('car', 0.8, 1)]
    assert tracker.update([], now=5) == []
    assert tracker.update([det('car')], now=6) == []      # back within 10 s: same incident
    assert tracker.update([], now=17) == []
    assert tracker.update([det('car')], now=18) == [('car', 0.8, 1)]


# --- service --------------------------------------------------------------------

class FakeDetector:
    def __init__(self, *detections: Detection) -> None:
        self.detections = list(detections)

    def detect(self, image: np.ndarray) -> list[Detection]:
        return self.detections


def frame(seq: int, t: float = 1_700_000_000.0) -> Frame:
    return Frame(seq=seq, t=t, image=np.zeros((48, 64, 3), dtype=np.uint8))


def service(detector: Optional[FakeDetector], latest: Optional[Frame]) -> VisionService:
    vision = VisionService(frames=lambda: latest, position=lambda: (HOME, 18.24))
    vision._detector = detector  # what the worker thread does once the model is loaded
    return vision


def test_pipeline_streams_jpeg_and_records_alerts() -> None:
    latest = frame(1)
    vision = service(FakeDetector(det('person')), latest)
    vision.process(frame(1, t=latest.t))
    vision.process(frame(2, t=latest.t + 0.1))
    seq, jpeg = vision.jpeg()
    assert seq == 2 and jpeg is not None and jpeg[:2] == b'\xff\xd8'
    [event] = vision.events()
    assert (event.id, event.label, event.count, event.position, event.alt_m) == (1, 'person', 1, HOME, 18.2)
    assert vision.snapshot(1) is not None and vision.snapshot(2) is None
    state = vision.state()
    assert state.camera_online and state.detector_ready and state.last_event_id == 1
    assert [d.label for d in state.detections] == ['person']


def test_without_model_video_still_streams() -> None:
    vision = service(None, frame(1))
    vision.process(frame(1))
    assert vision.jpeg()[1] is not None
    state = vision.state()
    assert not state.detector_ready and state.detections == [] and vision.events() == []


def test_camera_offline_clears_detections() -> None:
    vision = service(FakeDetector(det('car')), None)
    vision.process(frame(1))
    state = vision.state()
    assert not state.camera_online and state.detections == [] and state.fps == 0


def test_model_download_is_checksum_verified(tmp_path: Path) -> None:
    source = tmp_path / 'model.onnx'
    source.write_bytes(b'weights')
    good = hashlib.sha256(b'weights').hexdigest()
    target = tmp_path / 'cache' / 'model.onnx'
    with pytest.raises(RuntimeError, match='checksum'):
        ensure_model(target, source.as_uri(), sha256='0' * 64)
    assert not target.exists()
    assert ensure_model(target, source.as_uri(), sha256=good).read_bytes() == b'weights'


# --- API ------------------------------------------------------------------------

@pytest.fixture
def client() -> TestClient:
    vision = service(FakeDetector(det('truck')), frame(1))
    vision.process(frame(1))
    vision.process(frame(2))
    app.state.vision = vision
    return TestClient(app)


def test_events_and_snapshot(client: TestClient) -> None:
    events = client.get(f'{API}/vision/events').json()
    assert [(e['id'], e['label'], e['altM']) for e in events] == [(1, 'truck', 18.2)]
    snapshot = client.get(f'{API}/vision/events/1/snapshot')
    assert snapshot.status_code == 200 and snapshot.headers['content-type'] == 'image/jpeg'
    assert client.get(f'{API}/vision/events/99/snapshot').status_code == 404


def test_vision_websocket(client: TestClient) -> None:
    with client.websocket_connect(f'{API}/ws/vision') as ws:
        state = ws.receive_json()
    assert state['cameraOnline'] and state['detectorReady'] and state['lastEventId'] == 1
    assert state['detections'][0]['label'] == 'truck'
