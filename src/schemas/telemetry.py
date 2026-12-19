"""Telemetry wire format. Keep in sync with src/client/src/types/telemetry.ts."""
from typing import Annotated, Optional
from pydantic import Field
from src.schemas.base import Schema


Latitude  = Annotated[float, Field(ge=-90,  le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]


class GeoPoint(Schema):
    lat: Latitude
    lon: Longitude


class Telemetry(Schema):
    """One vehicle state sample, as streamed on ``/ws/telemetry``."""

    t:                  int                = Field(gt=0,         description='Unix time, milliseconds')
    lat:                Latitude           = Field(...)
    lon:                Longitude          = Field(...)
    alt_m:              float              = Field(              description='Height above home, metres (PX4: -VehicleLocalPosition.z)')
    heading_deg:        float              = Field(ge=0, lt=360, description='Clockwise from true north')
    ground_speed_mps:   float              = Field(ge=0,         description='Horizontal speed')
    vertical_speed_mps: float              = Field(...,          description='Positive = climbing')
    armed:              bool               = Field(...)
    mode:               str                = Field(min_length=1, description='PX4 navigation state, e.g. MISSION, LAND, POSCTL')
    battery_pct:        Optional[float]    = Field(ge=0, le=100, description='None when unknown')
    home:               Optional[GeoPoint] = Field(default=None, description="PX4's local-frame origin, where alt_m = 0")


class Health(Schema):
    receiving: bool = Field(description='True once PX4 has a position fix')
