import { useState } from 'react';
import { goHome, pauseMission, startMission, uploadMission } from '../api/mission';
import type { Telemetry } from '../types/telemetry';
import {
  MAX_ALT_M,
  MAX_SPEED_MPS,
  MAX_WAYPOINTS,
  MIN_ALT_M,
  MIN_SPEED_MPS,
  type MissionStatus,
  type Waypoint,
} from '../types/mission';
import { toFeet } from '../units';

interface Props {
  route: Waypoint[];
  onRouteChange: (route: Waypoint[]) => void;
  planning: boolean;
  onPlanningChange: (planning: boolean) => void;
  defaultAltM: number;
  onDefaultAltChange: (altM: number) => void;
  latest: Telemetry | null;
  /** Commands need the live feed (bridge + PX4); the simulated feed can only draw. */
  live: boolean;
}

type Command = 'fly' | 'pause' | 'resume' | 'home';

const validAlt = (m: number) => Number.isFinite(m) && m >= MIN_ALT_M && m <= MAX_ALT_M;

function AltitudeInput({ value, onChange, label }: { value: number; onChange: (m: number) => void; label: string }) {
  return (
    <span className="alt-input">
      <input
        type="number"
        inputMode="decimal"
        min={MIN_ALT_M}
        max={MAX_ALT_M}
        step={1}
        value={Number.isFinite(value) ? value : ''}
        aria-label={label}
        aria-invalid={!validAlt(value)}
        onChange={(e) => onChange(e.target.value === '' ? NaN : Number(e.target.value))}
      />
      <span className="alt-unit">m</span>
      <span className="alt-ft">{Number.isFinite(value) ? `/ ${toFeet(value).toFixed(0)} ft` : ''}</span>
    </span>
  );
}

export default function RoutePanel({
  route, onRouteChange, planning, onPlanningChange, defaultAltM, onDefaultAltChange, latest, live,
}: Props) {
  const [speed, setSpeed] = useState('');
  const [returnHome, setReturnHome] = useState(true);
  const [busy, setBusy] = useState<Command | null>(null);
  const [error, setError] = useState<string | null>(null);

  const armed = latest?.armed ?? false;
  const mode = latest?.mode ?? '';
  const progress = latest?.mission ?? null;
  const unfinished = progress !== null && progress.current < progress.total;

  const speedMps = speed === '' ? null : Number(speed);
  const speedValid = speedMps === null || (Number.isFinite(speedMps) && speedMps >= MIN_SPEED_MPS && speedMps <= MAX_SPEED_MPS);
  const routeValid = route.length > 0 && route.every((w) => validAlt(w.altM)) && speedValid;

  const update = (i: number, patch: Partial<Waypoint>) =>
    onRouteChange(route.map((w, j) => (j === i ? { ...w, ...patch } : w)));
  const remove = (i: number) => onRouteChange(route.filter((_, j) => j !== i));
  const move = (i: number, by: -1 | 1) => {
    const next = [...route];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    onRouteChange(next);
  };

  const run = async (command: Command, action: () => Promise<MissionStatus>) => {
    setBusy(command);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const fly = () =>
    run('fly', async () => {
      await uploadMission({ waypoints: route, speedMps, returnHome });
      onPlanningChange(false);
      return startMission();
    });

  const disabledHint = !live ? 'Connect the live feed (REACT_APP_TELEMETRY_WS + just bridge) to fly' : undefined;

  return (
    <section className="panel route" aria-label="Route">
      <div className="route-head">
        <h2>Route</h2>
        <button type="button" className="chip" aria-pressed={planning} onClick={() => onPlanningChange(!planning)}>
          {planning ? 'Done editing' : 'Plan route'}
        </button>
      </div>

      {progress && (
        <p className="route-progress" aria-live="polite">
          {!unfinished
            ? `Route complete (${progress.total} points)`
            : `${armed ? 'Waypoint' : 'Stopped at waypoint'} ${progress.current + 1} / ${progress.total}`}
          {mode && <span className="badge badge-neutral">{mode}</span>}
        </p>
      )}

      {route.length === 0 ? (
        <p className="route-empty">
          {planning ? 'Click the map to add waypoints.' : 'Press “Plan route”, then click the map to add waypoints.'}
        </p>
      ) : (
        <ol className="wp-list">
          {route.map((w, i) => (
            <li key={i} className={armed && unfinished && progress?.current === i ? 'wp-row wp-current' : 'wp-row'}>
              <span className="wp-num">{i + 1}</span>
              <span className="wp-pos" title={`${w.lat}, ${w.lon}`}>
                {w.lat.toFixed(5)}
                <br />
                {w.lon.toFixed(5)}
              </span>
              <AltitudeInput value={w.altM} onChange={(altM) => update(i, { altM })} label={`Waypoint ${i + 1} altitude, metres`} />
              <span className="wp-actions">
                <button type="button" aria-label={`Move waypoint ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
                <button type="button" aria-label={`Move waypoint ${i + 1} down`} disabled={i === route.length - 1} onClick={() => move(i, 1)}>↓</button>
                <button type="button" aria-label={`Remove waypoint ${i + 1}`} onClick={() => remove(i)}>✕</button>
              </span>
            </li>
          ))}
        </ol>
      )}
      {route.length >= MAX_WAYPOINTS && <p className="route-note">Maximum of {MAX_WAYPOINTS} waypoints.</p>}

      <div className="route-settings">
        <label>
          <span>New point altitude</span>
          <AltitudeInput value={defaultAltM} onChange={onDefaultAltChange} label="Default altitude for new waypoints, metres" />
        </label>
        <label>
          <span>Speed</span>
          <span className="alt-input">
            <input
              type="number"
              inputMode="decimal"
              min={MIN_SPEED_MPS}
              max={MAX_SPEED_MPS}
              step={0.5}
              placeholder="PX4"
              value={speed}
              aria-label="Cruise speed, metres per second (empty = PX4 default)"
              aria-invalid={!speedValid}
              onChange={(e) => setSpeed(e.target.value)}
            />
            <span className="alt-unit">m/s</span>
          </span>
        </label>
        <label className="check">
          <input type="checkbox" checked={returnHome} onChange={(e) => setReturnHome(e.target.checked)} />
          <span>Return home after last point</span>
        </label>
      </div>

      <div className="route-actions" title={disabledHint}>
        <button type="button" className="primary" disabled={!live || !routeValid || busy !== null} onClick={fly}>
          {busy === 'fly' ? 'Uploading…' : 'Fly route'}
        </button>
        <button type="button" disabled={!live || !armed || mode !== 'MISSION' || busy !== null} onClick={() => run('pause', pauseMission)}>
          Pause
        </button>
        <button type="button" disabled={!live || !armed || mode === 'MISSION' || !unfinished || busy !== null} onClick={() => run('resume', startMission)}>
          Resume
        </button>
        <button type="button" className="danger" disabled={!live || !armed || mode === 'RTL' || busy !== null} onClick={() => run('home', goHome)}>
          Home
        </button>
        <button type="button" disabled={route.length === 0 || busy !== null} onClick={() => onRouteChange([])}>
          Clear
        </button>
      </div>
      {!live && <p className="route-note">{disabledHint}.</p>}
      {error && <p className="route-error" role="alert">{error}</p>}
    </section>
  );
}
