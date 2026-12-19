/** Camera + AI detection wire format. Keep in sync with src/schemas/vision.py. */

/** Fractions of the frame (0..1), origin top-left. */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Detection {
  /** COCO class: person, bicycle, car, motorcycle, bus or truck. */
  label: string;
  /** 0..1 */
  score: number;
  box: Box;
}

/** Streamed on /ws/vision a few times a second. */
export interface VisionState {
  t: number;
  cameraOnline: boolean;
  detectorReady: boolean;
  fps: number;
  detections: Detection[];
  /** Newest alert id; refetch /vision/events when it changes. */
  lastEventId: number | null;
}

/** A watched object class came into view. */
export interface VisionEvent {
  id: number;
  /** Unix time, milliseconds. */
  t: number;
  label: string;
  score: number;
  count: number;
  /** Drone position when the alert fired. */
  position: { lat: number; lon: number } | null;
  /** Drone height above home, metres. */
  altM: number | null;
}
