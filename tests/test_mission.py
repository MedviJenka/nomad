"""Mission schemas, geo helper and the MAVSDK mapping. Run with ``just test``."""
import math
import pytest
from pydantic import ValidationError
from mavsdk.plugins.mission import MissionItem
from src.functions.geo import distance_m
from src.schemas import GeoPoint, MissionPlan, Waypoint
from src.services.mission import MissionService, VehicleNotLinked, to_px4_plan


HOME = GeoPoint(lat=47.397742, lon=8.545594)


def waypoint(**overrides: float) -> dict:
    return {'lat': HOME.lat, 'lon': HOME.lon, 'altM': 30.0, **overrides}


# --- schemas --------------------------------------------------------------------

@pytest.mark.parametrize('alt_m', [1.9, 120.1, math.nan])
def test_waypoint_rejects_altitude_out_of_range(alt_m: float) -> None:
    with pytest.raises(ValidationError):
        Waypoint.model_validate(waypoint(altM=alt_m))


@pytest.mark.parametrize('field, value', [('lat', 90.5), ('lon', -180.5)])
def test_waypoint_rejects_bad_coordinates(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        Waypoint.model_validate(waypoint(**{field: value}))


@pytest.mark.parametrize('count', [0, 51])
def test_plan_limits_waypoint_count(count: int) -> None:
    with pytest.raises(ValidationError):
        MissionPlan.model_validate({'waypoints': [waypoint()] * count})


@pytest.mark.parametrize('speed', [0.5, 15.5])
def test_plan_limits_speed(speed: float) -> None:
    with pytest.raises(ValidationError):
        MissionPlan.model_validate({'waypoints': [waypoint()], 'speedMps': speed})


def test_plan_wire_format_is_camel_case_with_defaults() -> None:
    plan = MissionPlan.model_validate({'waypoints': [waypoint()]})
    assert plan.return_home is True
    assert plan.speed_mps is None
    assert plan.model_dump(mode='json') == {
        'waypoints': [{'lat': HOME.lat, 'lon': HOME.lon, 'altM': 30.0}],
        'speedMps': None,
        'returnHome': True,
    }


# --- geo ------------------------------------------------------------------------

def test_distance_is_zero_for_same_point() -> None:
    assert distance_m(HOME, HOME) == 0


def test_distance_matches_known_values() -> None:
    north = GeoPoint(lat=HOME.lat + 1, lon=HOME.lon)
    assert distance_m(HOME, north) == pytest.approx(111_195, rel=1e-3)  # 1 degree of latitude
    east = GeoPoint(lat=HOME.lat, lon=HOME.lon + 0.001)
    assert distance_m(HOME, east) == pytest.approx(75.3, abs=0.5)       # shrinks with cos(latitude)


# --- MAVSDK mapping -------------------------------------------------------------

def test_to_px4_plan_maps_each_waypoint() -> None:
    plan = MissionPlan.model_validate({
        'waypoints': [waypoint(altM=20.0), waypoint(lat=HOME.lat + 0.001, altM=40.0)],
        'speedMps': 5.0,
    })
    items = to_px4_plan(plan).mission_items
    assert len(items) == 2
    first, second = items
    assert (first.latitude_deg, first.longitude_deg, first.relative_altitude_m) == (HOME.lat, HOME.lon, 20.0)
    assert second.latitude_deg == pytest.approx(HOME.lat + 0.001)
    assert second.relative_altitude_m == 40.0
    assert all(item.speed_m_s == 5.0 and item.is_fly_through for item in items)
    assert all(item.vehicle_action == MissionItem.VehicleAction.NONE for item in items)


def test_to_px4_plan_leaves_speed_to_px4_when_unset() -> None:
    items = to_px4_plan(MissionPlan.model_validate({'waypoints': [waypoint()]})).mission_items
    assert math.isnan(items[0].speed_m_s)
    to_px4_plan(MissionPlan.model_validate({'waypoints': [waypoint()]})).to_c_struct()  # every C field is settable


# --- service without a vehicle --------------------------------------------------

def test_commands_need_a_link() -> None:
    service = MissionService()  # never started: no MAVLink link
    assert service.status().linked is False
    plan = MissionPlan.model_validate({'waypoints': [waypoint()]})
    for command in (lambda: service.upload(plan), lambda: service.start_mission(armed=False), service.pause, service.go_home):
        with pytest.raises(VehicleNotLinked):
            command()


def test_progress_is_none_without_a_mission() -> None:
    service = MissionService()

    class Progress:
        current, total = 0, 0

    service._on_progress(Progress(), None)
    assert service.progress() is None
    Progress.current, Progress.total = 2, 5
    service._on_progress(Progress(), None)
    assert service.progress().model_dump() == {'current': 2, 'total': 5}
