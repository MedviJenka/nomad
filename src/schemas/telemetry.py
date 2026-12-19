"""Telemetry wire format. Keep in sync with src/client/src/types/telemetry.ts."""
from typing import Optional
from pydantic import Field
from src.schemas.base import Schema
from src.schemas.geo import GeoPoint, Latitude, Longitude
from src.schemas.mission import MissionProgress


class Telemetry(Schema):
    """One vehicle state sample, as streamed on ``/ws/telemetry``."""

    t:                  int                       = Field(gt=0,         description='Unix time, milliseconds')
    lat:                Latitude                  = Field(...)
    lon:                Longitude                 = Field(...)
    alt_m:              float                     = Field(              description='Height above home, metres (MAVSDK Position.relative_altitude_m)')
    heading_deg:        float                     = Field(ge=0, lt=360, description='Clockwise from true north')
    ground_speed_mps:   float                     = Field(ge=0,         description='Horizontal speed')
    vertical_speed_mps: float                     = Field(...,          description='Positive = climbing')
    armed:              bool                      = Field(...)
    mode:               str                       = Field(min_length=1, description='Flight mode, e.g. MISSION, LAND, RTL, LOITER')
    battery_pct:        Optional[float]           = Field(ge=0, le=100, description='None when unknown')
    home:               Optional[GeoPoint]        = Field(default=None, description='Home position, where alt_m = 0')
    mission:            Optional[MissionProgress] = Field(default=None, description='Progress of the uploaded mission; None before one is known')


class Health(Schema):
    receiving:    bool = Field(description='True once PX4 has a position fix')
    vehicle_link: bool = Field(description='True once MAVSDK has found PX4 (needed for /mission commands)')
