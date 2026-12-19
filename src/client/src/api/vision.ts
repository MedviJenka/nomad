import type { VisionEvent } from '../types/vision';
import { API_URL } from './mission';

/** Annotated MJPEG feed: usable directly as an <img> src. */
export const CAMERA_STREAM_URL = `${API_URL}/camera/stream`;

/** ws(s):// twin of the API root. */
export const VISION_WS_URL = `${API_URL.replace(/^http/, 'ws')}/ws/vision`;

export const snapshotUrl = (eventId: number) => `${API_URL}/vision/events/${eventId}/snapshot`;

export async function getVisionEvents(): Promise<VisionEvent[]> {
  const response = await fetch(`${API_URL}/vision/events`);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return (await response.json()) as VisionEvent[];
}
