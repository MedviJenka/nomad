"""HTTP layer of the mission API with fake telemetry/MAVSDK. Run with ``just test``.

``TestClient(app)`` without ``with`` skips the lifespan, so no MAVLink port is opened.
"""
from typing import Optional
import pytest
from fastapi.testclient import TestClient
from mavsdk.plugins.action import ActionError, ActionResult
from settings import Config
from src.api.app import app
from src.schemas import GeoPoint, MissionPlan, MissionStatus, Telemetry
from src.services.mission import VehicleNotLinked


API = f'/api/{Config.API_VERSION}'
HOME = GeoPoint(lat=47.397742, lon=8.545594)


def sample(home: Optional[GeoPoint] = HOME, armed: bool = False) -> Telemetry:
    return Telemetry(t=1, lat=HOME.lat, lon=HOME.lon, alt_m=0, heading_deg=0, ground_speed_mps=0,
                     vertical_speed_mps=0, armed=armed, mode='LOITER', battery_pct=None, home=home)


class FakeTelemetry:
    def __init__(self, latest: Optional[Telemetry]) -> None:
        self.latest = latest

    def snapshot(self) -> tuple[int, Optional[Telemetry]]:
        return 1, self.latest


class FakeMissions:
    linked = True

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.error: Optional[Exception] = None

    def _run(self, *call) -> MissionStatus:
        self.calls.append(call)
        if self.error:
            raise self.error
        return MissionStatus(linked=True)

    def status(self) -> MissionStatus:
        return MissionStatus(linked=True)

    def progress(self) -> None:
        return None

    def upload(self, plan: MissionPlan) -> MissionStatus:
        return self._run('upload', len(plan.waypoints))

    def start_mission(self, armed: bool) -> MissionStatus:
        return self._run('start', armed)

    def pause(self) -> MissionStatus:
        return self._run('pause')

    def go_home(self) -> MissionStatus:
        return self._run('home')


@pytest.fixture
def missions() -> FakeMissions:
    fake = FakeMissions()
    app.state.missions = fake
    app.state.telemetry = FakeTelemetry(sample())
    return fake


@pytest.fixture
def client(missions: FakeMissions) -> TestClient:
    return TestClient(app)


def route(*points: tuple[float, float]) -> dict:
    return {'waypoints': [{'lat': lat, 'lon': lon, 'altM': 30} for lat, lon in points]}


def test_upload_near_home(client: TestClient, missions: FakeMissions) -> None:
    response = client.post(f'{API}/mission', json=route((HOME.lat + 0.001, HOME.lon)))
    assert response.status_code == 200
    assert response.json() == {'plan': None, 'progress': None, 'linked': True}
    assert missions.calls == [('upload', 1)]


def test_upload_rejects_points_far_from_home(client: TestClient, missions: FakeMissions) -> None:
    response = client.post(f'{API}/mission', json=route((HOME.lat, HOME.lon), (HOME.lat + 0.05, HOME.lon)))  # ~5.5 km
    assert response.status_code == 422
    assert '[2]' in response.json()['detail']
    assert missions.calls == []


def test_upload_needs_home(client: TestClient, missions: FakeMissions) -> None:
    app.state.telemetry = FakeTelemetry(sample(home=None))
    assert client.post(f'{API}/mission', json=route((HOME.lat, HOME.lon))).status_code == 503


def test_upload_validates_body(client: TestClient) -> None:
    assert client.post(f'{API}/mission', json={'waypoints': []}).status_code == 422


def test_start_passes_armed_state(client: TestClient, missions: FakeMissions) -> None:
    app.state.telemetry = FakeTelemetry(sample(armed=True))
    assert client.post(f'{API}/mission/start').status_code == 200
    assert missions.calls == [('start', True)]


@pytest.mark.parametrize('path, call', [('/mission/pause', ('pause',)), ('/mission/home', ('home',))])
def test_commands(client: TestClient, missions: FakeMissions, path: str, call: tuple) -> None:
    app.state.telemetry = FakeTelemetry(sample(armed=True))
    assert client.post(f'{API}{path}').status_code == 200
    assert missions.calls == [call]


def test_home_refused_on_the_ground(client: TestClient, missions: FakeMissions) -> None:
    response = client.post(f'{API}/mission/home')  # fixture sample is disarmed
    assert response.status_code == 409
    assert missions.calls == []


def test_no_link_is_503(client: TestClient, missions: FakeMissions) -> None:
    missions.error = VehicleNotLinked('PX4 is not connected over MAVLink yet')
    assert client.post(f'{API}/mission/pause').status_code == 503


def test_px4_refusal_is_409(client: TestClient, missions: FakeMissions) -> None:
    app.state.telemetry = FakeTelemetry(sample(armed=True))
    missions.error = ActionError(ActionResult.COMMAND_DENIED, 'return_to_launch()')
    response = client.post(f'{API}/mission/home')
    assert response.status_code == 409
    assert response.json()['detail'] == 'PX4 refused: COMMAND_DENIED'


def test_health_and_cors(client: TestClient) -> None:
    response = client.get(f'{API}/health', headers={'Origin': 'http://localhost:3000'})
    assert response.json() == {'receiving': True, 'vehicleLink': True}
    assert response.headers['access-control-allow-origin'] == 'http://localhost:3000'


def test_routes_are_versioned(client: TestClient) -> None:
    assert client.get('/health').status_code == 404
    assert client.get(f'{API}/mission').status_code == 200
