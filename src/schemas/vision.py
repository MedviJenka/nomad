"""Camera + AI detection wire format. Keep in sync with src/client/src/types/vision.ts."""
from typing import Optional
from pydantic import Field
from src.schemas.base import Schema
from src.schemas.geo import GeoPoint


class Box(Schema):
    """Bounding box as fractions of the frame (0..1), origin top-left, so it fits any display size."""

    x: float = Field(ge=0, le=1, description='Left edge')
    y: float = Field(ge=0, le=1, description='Top edge')
    w: float = Field(ge=0, le=1, description='Width')
    h: float = Field(ge=0, le=1, description='Height')


class Detection(Schema):
    label: str   = Field(min_length=1, description='COCO class name, e.g. person, car')
    score: float = Field(ge=0, le=1,   description='Detector confidence')
    box:   Box   = Field(...)


class VisionState(Schema):
    """Streamed on ``/ws/vision`` a few times a second."""

    t:               int             = Field(gt=0,          description='Unix time, milliseconds')
    camera_online:   bool            = Field(...,           description='Frames arrived from the drone camera recently')
    detector_ready:  bool            = Field(...,           description='The AI model is loaded')
    fps:             float           = Field(ge=0,          description='Processed frames per second')
    detections:      list[Detection] = Field(default=[],    description='Objects in the latest processed frame')
    last_event_id:   Optional[int]   = Field(default=None,  description='Newest alert id; fetch /vision/events when it changes')


class VisionEvent(Schema):
    """An alert: a watched object class came into view. The snapshot is at ``/vision/events/{id}/snapshot``."""

    id:       int                = Field(ge=1)
    t:        int                = Field(gt=0,         description='Unix time, milliseconds')
    label:    str                = Field(min_length=1)
    score:    float              = Field(ge=0, le=1)
    count:    int                = Field(ge=1,         description='How many objects of this class were in view')
    position: Optional[GeoPoint] = Field(default=None, description='Drone position when the alert fired')
    alt_m:    Optional[float]    = Field(default=None, description='Drone height above home, metres')
