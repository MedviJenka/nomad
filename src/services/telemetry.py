"""ROS 2 node that turns PX4's uORB topics into the UI's ``Telemetry`` sample (src/client/src/types/telemetry.ts)."""
import math
import threading
import time
from typing import Any, Optional
from pydantic import ValidationError
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from px4_msgs.msg import BatteryStatus, VehicleGlobalPosition, VehicleLocalPosition, VehicleStatus
from src.schemas import GeoPoint, Telemetry


def px4_topic(name: str, message_type: type) -> str:
    """PX4 suffixes versioned messages with ``_v<N>`` (e.g. vehicle_status_v1); read N from the message itself."""
    version = getattr(message_type, 'MESSAGE_VERSION', 0)
    return f'/fmu/out/{name}_v{version}' if version else f'/fmu/out/{name}'


def _nav_state_names() -> dict[int, str]:
    """VehicleStatus.NAVIGATION_STATE_* constants -> short names like MISSION, LAND, POSCTL."""
    names: dict[int, str] = {}
    for attr in dir(type(VehicleStatus)):  # rclpy exposes message constants on the metaclass
        if attr.startswith('NAVIGATION_STATE_') and attr != 'NAVIGATION_STATE_MAX':
            names.setdefault(getattr(VehicleStatus, attr), attr.removeprefix('NAVIGATION_STATE_').removeprefix('AUTO_'))
    return names


NAV_STATES = _nav_state_names()


class TelemetryNode(Node):
    """Keeps the latest PX4 messages; ``snapshot()`` is safe to call from another thread."""

    def __init__(self) -> None:
        super().__init__('telemetry_bridge')
        self._lock = threading.Lock()
        self._seq = 0
        self._global: Optional[VehicleGlobalPosition] = None
        self._local: Optional[VehicleLocalPosition] = None
        self._status: Optional[VehicleStatus] = None
        self._battery: Optional[BatteryStatus] = None
        # PX4 publishes best-effort; a reliable (default) subscriber would never match it.
        for message_type, name, attr in (
            (VehicleGlobalPosition, 'vehicle_global_position', '_global'),
            (VehicleLocalPosition, 'vehicle_local_position', '_local'),
            (VehicleStatus, 'vehicle_status', '_status'),
            (BatteryStatus, 'battery_status', '_battery'),
        ):
            topic = px4_topic(name, message_type)
            self.create_subscription(message_type, topic, self._store(attr), qos_profile_sensor_data)
            self.get_logger().info(f'subscribed to {topic}')

    def _store(self, attr: str):
        def callback(message: Any) -> None:
            with self._lock:
                setattr(self, attr, message)
                self._seq += 1
        return callback

    def snapshot(self) -> tuple[int, Optional[Telemetry]]:
        """``(sequence, sample)``; the sequence changes whenever PX4 sent something new. ``None`` until a valid fix."""
        with self._lock:
            seq, g, local, status, battery = self._seq, self._global, self._local, self._status, self._battery
        if g is None or local is None or not getattr(g, 'lat_lon_valid', True):
            return seq, None
        try:
            return seq, to_telemetry(g, local, status, battery, now_ms=int(time.time() * 1000))
        except ValidationError as error:
            self.get_logger().warning(f'dropping invalid telemetry: {error}', throttle_duration_sec=5.0)
            return seq, None


def _heading_deg(radians: float) -> float:
    """PX4 heading (-pi..pi, NED) -> 0..360; ``% 360`` alone can return 360.0 for tiny negatives."""
    if not math.isfinite(radians):
        return 0.0
    degrees = math.degrees(radians) % 360
    return 0.0 if degrees >= 360 else degrees


def to_telemetry(
    g: VehicleGlobalPosition,
    local: VehicleLocalPosition,
    status: Optional[VehicleStatus],
    battery: Optional[BatteryStatus],
    now_ms: int,
) -> Telemetry:
    """Map the latest PX4 messages to the wire schema; raises ``ValidationError`` on out-of-range values."""
    return Telemetry(
        t=now_ms,
        lat=g.lat,
        lon=g.lon,
        alt_m=-local.z,  # NED: z is down from the local origin (home)
        heading_deg=_heading_deg(local.heading),
        ground_speed_mps=math.hypot(local.vx, local.vy),
        vertical_speed_mps=-local.vz,
        armed=status is not None and status.arming_state == VehicleStatus.ARMING_STATE_ARMED,
        mode=NAV_STATES.get(status.nav_state, str(status.nav_state)) if status else 'UNKNOWN',
        battery_pct=round(min(battery.remaining, 1.0) * 100, 1) if battery and battery.remaining >= 0 else None,
        home=GeoPoint(lat=local.ref_lat, lon=local.ref_lon) if local.xy_global else None,
    )
