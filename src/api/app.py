"""Streams PX4 telemetry and the AI-annotated camera feed to the React UI, and flies routes drawn on its map.

Talks to PX4 over MAVLink only (MAVSDK); run where PX4's UDP 14540 link reaches: ``just bridge``.
Every endpoint lives under ``/api/{API_VERSION}``.
"""
import asyncio
from contextlib import asynccontextmanager, contextmanager
from collections.abc import AsyncIterator, Iterator
from typing import Optional
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from mavsdk.plugins.action import ActionError
from mavsdk.plugins.mission import MissionError
from settings import Config
from src.functions.geo import distance_m
from src.functions.logger import Logger
from src.schemas import GeoPoint, Health, MissionPlan, MissionStatus, VisionEvent
from src.schemas.mission import MAX_RANGE_M
from src.services.mission import MissionService, VehicleNotLinked
from src.services.link import VehicleLink
from src.services.telemetry import TelemetryService
from src.services.camera import CameraService
from src.services.vision import VisionService


SEND_HZ = 20
VISION_HZ = 5
STREAM_POLL_S = 1 / 30
STREAM_BOUNDARY = 'frame'

# The React dev server (`just ui-up`) calls this API from another port.
UI_ORIGINS = ['http://localhost:3000', 'http://127.0.0.1:3000']

log = Logger(name='api')

router = APIRouter(prefix=f'/api/{Config.API_VERSION}')


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Keep one MAVLink link open for the server's lifetime; both services attach to it once PX4 shows up."""
    telemetry = TelemetryService()
    missions = MissionService()
    link = VehicleLink()
    link.start(telemetry.attach, missions.attach)
    camera = CameraService()
    camera.start()
    vision = VisionService(frames=camera.latest, position=lambda: drone_position(telemetry))
    vision.start()
    app.state.telemetry = telemetry
    app.state.missions = missions
    app.state.vision = vision

    try:
        yield
    finally:
        vision.stop()
        camera.stop()
        missions.stop()
        telemetry.stop()
        link.stop()


def drone_position(telemetry: TelemetryService) -> Optional[tuple[GeoPoint, float]]:
    """Where the drone is, to pin alerts on the map."""
    _, sample = telemetry.snapshot()
    return (GeoPoint(lat=sample.lat, lon=sample.lon), sample.alt_m) if sample is not None else None


@contextmanager
def px4_errors() -> Iterator[None]:
    """No MAVLink link yet -> 503; PX4 refused the command -> 409 with its reason."""
    try:
        yield
    except VehicleNotLinked as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except (MissionError, ActionError) as error:
        raise HTTPException(status_code=409, detail=f'PX4 refused: {error.result.name}') from error


# --- telemetry ------------------------------------------------------------------

@router.get('/health')
def health(request: Request) -> Health:
    _, sample = request.app.state.telemetry.snapshot()
    return Health(receiving=sample is not None, vehicle_link=request.app.state.missions.linked)


@router.websocket('/ws/telemetry')
async def telemetry(ws: WebSocket) -> None:
    """Send the latest sample at up to ``SEND_HZ``, only when PX4 published something new."""
    await ws.accept()
    node: TelemetryService = ws.app.state.telemetry
    missions: MissionService = ws.app.state.missions
    last_seq = -1
    try:
        while True:
            seq, sample = node.snapshot()
            if sample is not None and seq != last_seq:
                sample = sample.model_copy(update={'mission': missions.progress()})
                await ws.send_text(sample.model_dump_json())
                last_seq = seq
            await asyncio.sleep(1 / SEND_HZ)
    except WebSocketDisconnect:
        pass


# --- missions (plain `def`: MAVSDK blocks, so these run in the threadpool) -------

@router.get('/mission')
def get_mission(request: Request) -> MissionStatus:
    """Last uploaded route and its progress, so the UI can redraw it after a reload."""
    return request.app.state.missions.status()


@router.post('/mission')
def upload_mission(plan: MissionPlan, request: Request) -> MissionStatus:
    """Upload a route, replacing any previous one. Every waypoint must be within ``MAX_RANGE_M`` of home."""
    _, sample = request.app.state.telemetry.snapshot()
    if sample is None or sample.home is None:
        raise HTTPException(status_code=503, detail='No home position from PX4 yet')
    too_far = [index for index, waypoint in enumerate(plan.waypoints, start=1) if distance_m(sample.home, waypoint) > MAX_RANGE_M]
    if too_far:
        raise HTTPException(status_code=422, detail=f'Waypoint(s) {too_far} are more than {MAX_RANGE_M:.0f} m from home')
    with px4_errors():
        return request.app.state.missions.upload(plan)


@router.post('/mission/start')
def start_mission(request: Request) -> MissionStatus:
    """Arm if needed and fly the uploaded route; after a pause, resume it."""
    _, sample = request.app.state.telemetry.snapshot()
    with px4_errors():
        return request.app.state.missions.start_mission(armed=sample is not None and sample.armed)


@router.post('/mission/pause')
def pause_mission(request: Request) -> MissionStatus:
    """Hold position; ``/mission/start`` resumes."""
    with px4_errors():
        return request.app.state.missions.pause()


@router.post('/mission/home')
def go_home(request: Request) -> MissionStatus:
    """Return to launch: fly back home and land, from anywhere in flight."""
    _, sample = request.app.state.telemetry.snapshot()
    if sample is None or not sample.armed:
        # PX4 would accept RTL on the ground and then refuse to arm in it.
        raise HTTPException(status_code=409, detail='Drone is not armed; nothing to return from')
    with px4_errors():
        return request.app.state.missions.go_home()


# --- camera + AI vision ----------------------------------------------------------

@router.get('/camera/stream')
async def camera_stream(request: Request) -> StreamingResponse:
    """Annotated camera feed as MJPEG: works directly as ``<img src>``, no player needed."""
    vision: VisionService = request.app.state.vision

    async def frames() -> AsyncIterator[bytes]:
        last_seq = -1
        while not await request.is_disconnected():
            seq, jpeg = vision.jpeg()
            if jpeg is not None and seq != last_seq:
                last_seq = seq
                head = f'--{STREAM_BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n'
                yield head.encode() + jpeg + b'\r\n'
            await asyncio.sleep(STREAM_POLL_S)

    return StreamingResponse(frames(), media_type=f'multipart/x-mixed-replace; boundary={STREAM_BOUNDARY}',
                             headers={'Cache-Control': 'no-store'})


@router.websocket('/ws/vision')
async def vision_state(ws: WebSocket) -> None:
    """Camera/detector status and the latest detections at ``VISION_HZ``."""
    await ws.accept()
    vision: VisionService = ws.app.state.vision
    try:
        while True:
            await ws.send_text(vision.state().model_dump_json())
            await asyncio.sleep(1 / VISION_HZ)
    except WebSocketDisconnect:
        pass


@router.get('/vision/events')
def vision_events(request: Request) -> list[VisionEvent]:
    """Recent alerts, newest first (kept in memory, last 50)."""
    return request.app.state.vision.events()


@router.get('/vision/events/{event_id}/snapshot', response_class=Response, responses={200: {'content': {'image/jpeg': {}}}})
def vision_snapshot(event_id: int, request: Request) -> Response:
    """The annotated frame that triggered an alert."""
    jpeg = request.app.state.vision.snapshot(event_id)
    if jpeg is None:
        raise HTTPException(status_code=404, detail=f'No snapshot for event {event_id}')
    return Response(content=jpeg, media_type='image/jpeg', headers={'Cache-Control': 'max-age=3600'})


app = FastAPI(title='Drone', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=UI_ORIGINS, allow_methods=['GET', 'POST'], allow_headers=['Content-Type'])
# After the routes above: include_router copies the routes the router has at this point.
app.include_router(router=router)
