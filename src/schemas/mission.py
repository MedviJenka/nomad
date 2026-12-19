"""Mission wire format. Keep in sync with src/client/src/types/mission.ts."""
from typing import Optional
from pydantic import Field
from src.schemas.base import Schema
from src.schemas.geo import Latitude, Longitude


MIN_ALT_M      = 2.0
MAX_ALT_M      = 120.0  # common legal ceiling for small drones (~400 ft)
MAX_WAYPOINTS  = 50
MIN_SPEED_MPS  = 1.0
MAX_SPEED_MPS  = 15.0
MAX_RANGE_M    = 2000.0  # max distance of any waypoint from home (checked against PX4's home on upload)


class Waypoint(Schema):
    lat:   Latitude  = Field(...)
    lon:   Longitude = Field(...)
    alt_m: float     = Field(ge=MIN_ALT_M, le=MAX_ALT_M, description='Height above home, metres')


class MissionPlan(Schema):
    """A route drawn on the map, flown by PX4 as a native mission."""

    waypoints:   list[Waypoint]  = Field(min_length=1, max_length=MAX_WAYPOINTS)
    speed_mps:   Optional[float] = Field(default=None, ge=MIN_SPEED_MPS, le=MAX_SPEED_MPS, description='None = PX4 default cruise speed')
    return_home: bool            = Field(default=True, description='Return to launch and land after the last waypoint')


class MissionProgress(Schema):
    current: int = Field(ge=0, description='Index of the waypoint being flown to; equals total once finished')
    total:   int = Field(ge=0)


class MissionStatus(Schema):
    plan:     Optional[MissionPlan]     = Field(default=None, description='Last plan uploaded by this bridge')
    progress: Optional[MissionProgress] = Field(default=None)
    linked:   bool                      = Field(description='True once MAVSDK has found PX4')
