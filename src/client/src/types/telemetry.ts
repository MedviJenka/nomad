import type { MissionProgress } from './mission';

/**
 * One telemetry sample. A WebSocket feed (REACT_APP_TELEMETRY_WS) must send
 * one JSON object of this shape per message.
 */
export interface Telemetry {
  /** Unix time, milliseconds. */
  t: number;
  lat: number;
  lon: number;
  /** Height above the home/takeoff point, metres (PX4: -VehicleLocalPosition.z). */
  altM: number;
  /** 0-360, clockwise from true north. */
  headingDeg: number;
  groundSpeedMps: number;
  /** Positive = climbing. */
  verticalSpeedMps: number;
  armed: boolean;
  mode: string;
  /** 0-100, or null when unknown. */
  batteryPct: number | null;
  /** PX4's local-frame origin (where altM = 0). Live feed only. */
  home?: { lat: number; lon: number } | null;
  /** Progress of the uploaded mission. Live feed only. */
  mission?: MissionProgress | null;
}

export type FeedSource = 'live' | 'simulated';
export type ConnectionState = 'connecting' | 'open' | 'closed';
