"""Turns MAVSDK telemetry streams into the UI's ``Telemetry`` sample (src/client/src/types/telemetry.ts)."""
import math
import threading
import time
from typing import Any, Callable, Optional
from pydantic import ValidationError
from mavsdk import System
from mavsdk.plugins.telemetry import Battery, FlightMode, Heading, HomePosition, Position, VelocityNed
from mavsdk.plugins.telemetry import Telemetry as TelemetryPlugin
from src.functions.logger import Logger
from src.schemas import GeoPoint, Telemetry


log = Logger(name='telemetry')

# MAVSDK flight-mode names that differ from the ones the UI expects (PX4 nav-state names).
WARN_EVERY_S = 5.0

MODE_NAMES = {FlightMode.RETURN_TO_LAUNCH: 'RTL', FlightMode.HOLD: 'LOITER'}


class TelemetryService:
    """Keeps the latest value of each stream; ``snapshot()`` is safe to call from any thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._plugin: Optional[TelemetryPlugin] = None
        self._stopped = False
        self._position: Optional[Position] = None
        self._velocity: Optional[VelocityNed] = None
        self._heading: Optional[Heading] = None
        self._home: Optional[HomePosition] = None
        self._armed = False
        self._mode: Optional[FlightMode] = None
        self._battery: Optional[Battery] = None
        self._last_warning = 0.0

    # --- lifecycle -----------------------------------------------------------

    def attach(self, system: System) -> None:
        """Subscribe to PX4's streams; called by ``VehicleLink`` once PX4 is found."""
        plugin = TelemetryPlugin(system)
        plugin.subscribe_position(self._store('_position'))
        plugin.subscribe_velocity_ned(self._store('_velocity'))
        plugin.subscribe_heading(self._store('_heading'))
        plugin.subscribe_home(self._store('_home'))
        plugin.subscribe_armed(self._store('_armed'))
        plugin.subscribe_flight_mode(self._store('_mode'))
        plugin.subscribe_battery(self._store('_battery'))
        with self._lock:
            if self._stopped:
                plugin.destroy()
                return
            self._plugin = plugin

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            plugin, self._plugin = self._plugin, None
        if plugin is not None:
            plugin.destroy()

    def _store(self, attr: str) -> Callable[[Any, Any], None]:
        def callback(value: Any, _user_data: Any) -> None:
            with self._lock:
                setattr(self, attr, value)
                self._seq += 1
        return callback

    # --- state ---------------------------------------------------------------

    def snapshot(self) -> tuple[int, Optional[Telemetry]]:
        """``(sequence, sample)``; the sequence changes whenever PX4 sent something new. ``None`` until a valid fix."""
        with self._lock:
            seq = self._seq
            position, velocity, heading, home = self._position, self._velocity, self._heading, self._home
            armed, mode, battery = self._armed, self._mode, self._battery
        if position is None or not all(map(math.isfinite, (position.latitude_deg, position.longitude_deg, position.relative_altitude_m))):
            return seq, None
        try:
            return seq, to_telemetry(position, velocity, heading, home, armed, mode, battery, now_ms=int(time.time() * 1000))
        except ValidationError as error:
            if time.monotonic() - self._last_warning > WARN_EVERY_S:  # snapshot() runs at SEND_HZ per client
                self._last_warning = time.monotonic()
                log.fire('dropping invalid telemetry', level='warning', error=str(error))
            return seq, None


def _finite_or(value: float, default: float) -> float:
    return value if math.isfinite(value) else default


def _heading_deg(degrees: float) -> float:
    """Normalise to 0..360; ``% 360`` alone can return 360.0 for tiny negatives."""
    if not math.isfinite(degrees):
        return 0.0
    degrees %= 360
    return 0.0 if degrees >= 360 else degrees


def _home_point(home: Optional[HomePosition]) -> Optional[GeoPoint]:
    if home is None or not (math.isfinite(home.latitude_deg) and math.isfinite(home.longitude_deg)):
        return None
    return GeoPoint(lat=home.latitude_deg, lon=home.longitude_deg)


def _battery_pct(battery: Optional[Battery]) -> Optional[float]:
    if battery is None or not math.isfinite(battery.remaining_percent) or battery.remaining_percent < 0:
        return None
    return round(min(battery.remaining_percent, 100.0), 1)  # MAVSDK reports 0..100


def to_telemetry(
    position:  Position,
    velocity:  Optional[VelocityNed],
    heading:   Optional[Heading],
    home:      Optional[HomePosition],
    armed:     bool,
    mode:      Optional[FlightMode],
    battery:   Optional[Battery],
    now_ms:    int,
) -> Telemetry:
    """Map the latest MAVSDK values to the wire schema; raises ``ValidationError`` on out-of-range values."""
    north = _finite_or(velocity.north_m_s, 0.0) if velocity else 0.0
    east = _finite_or(velocity.east_m_s, 0.0) if velocity else 0.0
    down = _finite_or(velocity.down_m_s, 0.0) if velocity else 0.0
    return Telemetry(
        t=now_ms,
        lat=position.latitude_deg,
        lon=position.longitude_deg,
        alt_m=position.relative_altitude_m,  # above home
        heading_deg=_heading_deg(heading.heading_deg) if heading else 0.0,
        ground_speed_mps=math.hypot(north, east),
        vertical_speed_mps=-down,  # NED: down is positive
        armed=armed,
        mode=MODE_NAMES.get(mode, mode.name) if mode is not None else 'UNKNOWN',
        battery_pct=_battery_pct(battery),
        home=_home_point(home),
    )
