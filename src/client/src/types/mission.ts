/** Mission wire format. Keep in sync with src/schemas/mission.py. */

/** Same limits as the API (src/schemas/mission.py). */
export const MIN_ALT_M = 2;
export const MAX_ALT_M = 120;
export const MAX_WAYPOINTS = 50;
export const MIN_SPEED_MPS = 1;
export const MAX_SPEED_MPS = 15;

export interface Waypoint {
  lat: number;
  lon: number;
  /** Height above home, metres. */
  altM: number;
}

export interface MissionPlan {
  waypoints: Waypoint[];
  /** null = PX4's default cruise speed. */
  speedMps: number | null;
  /** Return to launch and land after the last waypoint. */
  returnHome: boolean;
}

export interface MissionProgress {
  /** Index of the waypoint being flown to; equals total once finished. */
  current: number;
  total: number;
}

export interface MissionStatus {
  /** Last plan uploaded by the bridge. */
  plan: MissionPlan | null;
  progress: MissionProgress | null;
  /** True once the bridge has a MAVLink link to PX4. */
  linked: boolean;
}
