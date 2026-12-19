"""MAVSDK telemetry -> wire schema mapping. Run with ``just test``."""
import math
import pytest
from mavsdk.plugins.telemetry import Battery, FlightMode, Heading, HomePosition, Position, VelocityNed
from src.services.telemetry import TelemetryService, to_telemetry


LAT, LON = 47.397742, 8.545594


def position(alt_m: float = 10.0) -> Position:
    return Position(latitude_deg=LAT, longitude_deg=LON, absolute_altitude_m=500.0, relative_altitude_m=alt_m)


def test_maps_full_sample() -> None:
    sample = to_telemetry(
        position(12.5),
        VelocityNed(north_m_s=3.0, east_m_s=4.0, down_m_s=-1.5),
        Heading(heading_deg=-1e-15),    # % 360 rounds this to 360.0
        HomePosition(latitude_deg=LAT, longitude_deg=LON),
        armed=True,
        mode=FlightMode.MISSION,
        battery=Battery(remaining_percent=87.34),
        now_ms=1,
    )
    assert (sample.lat, sample.lon, sample.alt_m) == (LAT, LON, 12.5)
    assert sample.ground_speed_mps == pytest.approx(5.0)
    assert sample.vertical_speed_mps == pytest.approx(1.5)  # NED down -> positive climb
    assert sample.heading_deg == 0.0
    assert sample.armed and sample.mode == 'MISSION'
    assert sample.battery_pct == 87.3
    assert sample.home is not None and sample.home.lat == LAT


@pytest.mark.parametrize('mode, name', [(FlightMode.RETURN_TO_LAUNCH, 'RTL'), (FlightMode.HOLD, 'LOITER'), (None, 'UNKNOWN')])
def test_mode_names_match_the_ui(mode, name: str) -> None:
    assert to_telemetry(position(), None, None, None, False, mode, None, now_ms=1).mode == name


def test_missing_streams_have_safe_defaults() -> None:
    sample = to_telemetry(position(), None, None, HomePosition(), False, None, Battery(), now_ms=1)  # NaN home/battery
    assert sample.home is None
    assert sample.battery_pct is None
    assert sample.ground_speed_mps == 0 and sample.vertical_speed_mps == 0 and sample.heading_deg == 0


def test_snapshot_waits_for_a_fix() -> None:
    service = TelemetryService()
    assert service.snapshot() == (0, None)
    service._store('_position')(Position(), None)  # all NaN: no fix yet
    seq, sample = service.snapshot()
    assert seq == 1 and sample is None
    service._store('_position')(position(), None)
    seq, sample = service.snapshot()
    assert seq == 2 and sample is not None and not math.isnan(sample.alt_m)
