import { useEffect, useRef, useState } from 'react';
import type { ConnectionState, FeedSource, Telemetry } from '../types/telemetry';

/** PX4 SITL default home position (Zurich). */
export const HOME = { lat: 47.397742, lon: 8.545594 };

const HISTORY_MS = 120_000;
const RECONNECT_MS = 2_000;
const SIM_TICK_MS = 250;
const M_PER_DEG_LAT = 111_320;

export interface TelemetryFeed {
  latest: Telemetry | null;
  /** Samples from the last two minutes, oldest first. */
  history: Telemetry[];
  source: FeedSource;
  connection: ConnectionState;
}

function isTelemetry(v: unknown): v is Telemetry {
  const o = v as Record<string, unknown>;
  return (
    typeof o === 'object' && o !== null &&
    typeof o.lat === 'number' && typeof o.lon === 'number' &&
    typeof o.altM === 'number' && typeof o.t === 'number'
  );
}

/** A takeoff, an orbit around home, and a landing, on repeat. */
function simulate(elapsedS: number): Omit<Telemetry, 't'> {
  const cycle = 180;
  const s = elapsedS % cycle;
  const radiusM = 120;
  const cruiseAlt = 30;
  // One full orbit during the 145 s cruise, so it lands back at home.
  const angularSpeed = (2 * Math.PI) / 145; // rad/s

  let altM: number;
  let verticalSpeedMps: number;
  let mode: string;
  if (s < 15) {
    altM = (cruiseAlt * s) / 15; verticalSpeedMps = cruiseAlt / 15; mode = 'TAKEOFF';
  } else if (s < 160) {
    altM = cruiseAlt + 3 * Math.sin(s / 8); verticalSpeedMps = (3 / 8) * Math.cos(s / 8); mode = 'MISSION';
  } else if (s < 175) {
    altM = cruiseAlt * (1 - (s - 160) / 15); verticalSpeedMps = -cruiseAlt / 15; mode = 'LAND';
  } else {
    altM = 0; verticalSpeedMps = 0; mode = 'LANDED';
  }

  const theta = Math.min(Math.max(s - 15, 0), 145) * angularSpeed;
  const east = radiusM * Math.sin(theta);
  const north = radiusM * (1 - Math.cos(theta));
  const lat = HOME.lat + north / M_PER_DEG_LAT;
  const lon = HOME.lon + east / (M_PER_DEG_LAT * Math.cos((HOME.lat * Math.PI) / 180));
  const flying = s >= 15 && s < 160;

  return {
    lat, lon, altM: Math.max(0, altM), verticalSpeedMps, mode,
    headingDeg: ((90 - (theta * 180) / Math.PI) % 360 + 360) % 360,
    groundSpeedMps: flying ? radiusM * angularSpeed : 0,
    armed: s < 175,
    batteryPct: Math.max(0, 100 - (elapsedS / 1800) * 100),
  };
}

/**
 * Telemetry from REACT_APP_TELEMETRY_WS when set (reconnects on drop),
 * otherwise from a local simulated flight.
 */
export function useTelemetry(): TelemetryFeed {
  const url = process.env.REACT_APP_TELEMETRY_WS;
  const source: FeedSource = url ? 'live' : 'simulated';
  const [history, setHistory] = useState<Telemetry[]>([]);
  const [connection, setConnection] = useState<ConnectionState>(url ? 'connecting' : 'open');
  const pending = useRef<Telemetry[]>([]);

  // Batch incoming samples into one state update per animation frame.
  useEffect(() => {
    let frame = 0;
    const flush = () => {
      if (pending.current.length) {
        const batch = pending.current;
        pending.current = [];
        setHistory((prev) => {
          const next = prev.concat(batch);
          const cutoff = next[next.length - 1].t - HISTORY_MS;
          const first = next.findIndex((p) => p.t >= cutoff);
          return first > 0 ? next.slice(first) : next;
        });
      }
      frame = requestAnimationFrame(flush);
    };
    frame = requestAnimationFrame(flush);
    return () => cancelAnimationFrame(frame);
  }, []);

  useEffect(() => {
    if (!url) {
      const start = Date.now();
      const id = setInterval(() => {
        const now = Date.now();
        pending.current.push({ t: now, ...simulate((now - start) / 1000) });
      }, SIM_TICK_MS);
      return () => clearInterval(id);
    }

    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let disposed = false;

    const connect = () => {
      setConnection('connecting');
      ws = new WebSocket(url);
      ws.onopen = () => setConnection('open');
      ws.onmessage = (ev) => {
        try {
          const msg: unknown = JSON.parse(ev.data);
          if (isTelemetry(msg)) pending.current.push(msg);
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onclose = () => {
        setConnection('closed');
        if (!disposed) retry = setTimeout(connect, RECONNECT_MS);
      };
    };
    connect();

    return () => {
      disposed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, [url]);

  return { latest: history[history.length - 1] ?? null, history, source, connection };
}
