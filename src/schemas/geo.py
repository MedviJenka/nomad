from typing import Annotated
from pydantic import Field
from src.schemas.base import Schema


Latitude  = Annotated[float, Field(ge=-90,  le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]


class GeoPoint(Schema):
    lat: Latitude
    lon: Longitude
