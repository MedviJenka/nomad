import { useEffect, useState } from 'react';
import { CAMERA_STREAM_URL, snapshotUrl } from '../api/vision';
import type { Detection } from '../types/vision';
import type { VisionFeed } from '../hooks/useVision';
import { formatAltitude } from '../units';

const RETRY_MS = 2_000;
const MAX_ALERTS_SHOWN = 8;

interface Props {
  vision: VisionFeed;
  /** Live telemetry feed configured (the camera comes from the same bridge). */
  live: boolean;
}

const title = (label: string) => label.charAt(0).toUpperCase() + label.slice(1);

/** "2 persons · 1 car" for the objects in the current frame. */
function summary(detections: Detection[]): string {
  const counts = new Map<string, number>();
  detections.forEach((d) => counts.set(d.label, (counts.get(d.label) ?? 0) + 1));
  return Array.from(counts, ([label, n]) => `${n} ${label}${n > 1 ? (label === 'bus' ? 'es' : 's') : ''}`).join(' · ');
}

const clock = (t: number) => new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

export default function CameraPanel({ vision, live }: Props) {
  const { state, events, connection } = vision;
  const online = !!state?.cameraOnline;
  // Bumped to reopen the MJPEG stream after an error (bridge restart).
  const [streamKey, setStreamKey] = useState(0);
  const [streamError, setStreamError] = useState(false);

  useEffect(() => {
    if (!streamError) return;
    const id = setTimeout(() => { setStreamError(false); setStreamKey((k) => k + 1); }, RETRY_MS);
    return () => clearTimeout(id);
  }, [streamError]);

  let placeholder: string | null = null;
  if (!live) placeholder = 'The camera needs the live bridge: set REACT_APP_TELEMETRY_WS.';
  else if (connection !== 'open') placeholder = 'Connecting to the bridge…';
  else if (!online) placeholder = 'No camera frames. Start the sim with a camera: just start patrol';

  const detections = online ? state?.detections ?? [] : [];

  return (
    <section className="panel camera" aria-label="Camera and AI detection">
      <div className="route-head">
        <h2>Camera · AI detection</h2>
        <div className="badges camera-badges">
          <span className={`badge ${online ? 'badge-good' : 'badge-neutral'}`}>
            <span aria-hidden="true">{online ? '●' : '○'}</span>
            {online ? `Live · ${state!.fps.toFixed(0)} fps` : 'No video'}
          </span>
          {live && connection === 'open' && (
            <span className={`badge ${state?.detectorReady ? 'badge-good' : 'badge-warning'}`}>
              <span aria-hidden="true">{state?.detectorReady ? '✓' : '…'}</span>
              {state?.detectorReady ? 'AI on' : 'AI loading'}
            </span>
          )}
        </div>
      </div>

      <div className="camera-view">
        {placeholder === null && !streamError ? (
          <img
            key={streamKey}
            src={`${CAMERA_STREAM_URL}?k=${streamKey}`}
            alt="Drone camera with AI detections"
            onError={() => setStreamError(true)}
          />
        ) : (
          <p className="camera-placeholder">{placeholder ?? 'Reconnecting to the video stream…'}</p>
        )}
      </div>

      <p className="camera-now" aria-live="polite">
        {online ? (detections.length ? `In view: ${summary(detections)}` : 'Nothing detected') : ' '}
      </p>

      <h3 className="camera-subhead">
        Alerts {events.length > 0 && <span className="alert-count">{events.length}</span>}
      </h3>
      {events.length === 0 ? (
        <p className="route-empty">No alerts yet. People and vehicles that stay in view raise one.</p>
      ) : (
        <ul className="alert-list">
          {events.slice(0, MAX_ALERTS_SHOWN).map((e) => (
            <li key={e.id} className={`alert-row ${e.label === 'person' ? 'alert-person' : 'alert-vehicle'}`}>
              <a href={snapshotUrl(e.id)} target="_blank" rel="noreferrer" title="Open snapshot">
                <img src={snapshotUrl(e.id)} alt={`${e.label} snapshot`} loading="lazy" />
              </a>
              <div className="alert-text">
                <div className="alert-title">
                  {title(e.label)}{e.count > 1 ? ` ×${e.count}` : ''}
                  <span className="alert-score">{Math.round(e.score * 100)}%</span>
                </div>
                <div className="alert-meta">
                  {clock(e.t)}
                  {e.altM !== null && <> · drone at {formatAltitude(e.altM)}</>}
                </div>
                {e.position && (
                  <div className="alert-meta">{e.position.lat.toFixed(5)}, {e.position.lon.toFixed(5)}</div>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
