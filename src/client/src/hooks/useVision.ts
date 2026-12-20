import { useEffect, useState } from 'react';
import { getVisionEvents, VISION_WS_URL } from '../api/vision';
import type { ConnectionState } from '../types/telemetry';
import type { VisionEvent, VisionState } from '../types/vision';

const RECONNECT_MS = 2_000;

export interface VisionFeed {
  state: VisionState | null;
  /** Alerts, newest first. */
  events: VisionEvent[];
  connection: ConnectionState;
}

function isVisionState(v: unknown): v is VisionState {
  const o = v as Record<string, unknown>;
  return typeof o === 'object' && o !== null && typeof o.cameraOnline === 'boolean' && Array.isArray(o.detections);
}

/** Camera/detector status from the bridge's /ws/vision (live feed only; reconnects on drop). */
export function useVision(enabled: boolean): VisionFeed {
  const [state, setState] = useState<VisionState | null>(null);
  const [events, setEvents] = useState<VisionEvent[]>([]);
  const [connection, setConnection] = useState<ConnectionState>('closed');
  const lastEventId = state?.lastEventId ?? null;

  useEffect(() => {
    if (!enabled) return;
    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let disposed = false;

    const connect = () => {
      setConnection('connecting');
      ws = new WebSocket(VISION_WS_URL);
      ws.onopen = () => {
        setConnection('open');
        setEvents([]); // the bridge may have restarted (ids start over); the next lastEventId refetches
      };
      ws.onmessage = (ev) => {
        try {
          const msg: unknown = JSON.parse(ev.data);
          if (isVisionState(msg)) setState(msg);
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onclose = () => {
        setConnection('closed');
        setState(null);
        if (!disposed) retry = setTimeout(connect, RECONNECT_MS);
      };
    };
    connect();

    return () => {
      disposed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, [enabled]);

  // The stream only carries the newest alert id; fetch the list when it moves.
  useEffect(() => {
    if (!enabled || lastEventId === null) return;
    let cancelled = false;
    getVisionEvents()
      .then((list) => { if (!cancelled) setEvents(list); })
      .catch(() => { /* bridge restarting: next id change retries */ });
    return () => { cancelled = true; };
  }, [enabled, lastEventId]);

  return { state, events, connection };
}
