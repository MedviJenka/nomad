import type { ConnectionState, FeedSource, Telemetry } from '../types/telemetry';
import { formatAltitude, toFeet } from '../units';

interface Props {
  latest: Telemetry | null;
  source: FeedSource;
  connection: ConnectionState;
}

function Stat({ label, value, unit, sub }: { label: string; value: string; unit?: string; sub?: string }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">
        {value}
        {unit && <span className="stat-unit">{unit}</span>}
      </div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

function compass(deg: number): string {
  const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  return dirs[Math.round(deg / 45) % 8];
}

export default function TelemetryPanel({ latest, source, connection }: Props) {
  const dash = '—';
  const t = latest;
  const battery = t?.batteryPct ?? null;
  const batteryStatus = battery === null ? null : battery < 20 ? 'critical' : battery < 40 ? 'warning' : 'good';

  return (
    <section className="panel" aria-label="Telemetry">
      <div className="badges">
        <span className={`badge ${t?.armed ? 'badge-warning' : 'badge-neutral'}`}>
          <span aria-hidden="true">{t?.armed ? '●' : '○'}</span>
          {t ? (t.armed ? 'Armed' : 'Disarmed') : 'No data'}
        </span>
        <span className="badge badge-neutral">{t?.mode ?? dash}</span>
        <span
          className={`badge ${connection === 'open' ? 'badge-good' : connection === 'connecting' ? 'badge-warning' : 'badge-critical'}`}
          title={source === 'simulated' ? 'Set REACT_APP_TELEMETRY_WS to use a live feed' : process.env.REACT_APP_TELEMETRY_WS}
        >
          <span aria-hidden="true">{connection === 'open' ? '✓' : connection === 'connecting' ? '…' : '✕'}</span>
          {source === 'simulated' ? 'Simulated feed' : `Live · ${connection}`}
        </span>
      </div>

      <div className="stats">
        <div className="stat">
          <div className="stat-label">Altitude</div>
          <div className="stat-value" aria-label={t ? formatAltitude(t.altM) : undefined}>
            {t ? (
              <>
                {t.altM.toFixed(1)}
                <span className="stat-unit">m</span>
                <span className="stat-sep" aria-hidden="true">/</span>
                {toFeet(t.altM).toFixed(0)}
                <span className="stat-unit">ft</span>
              </>
            ) : (
              dash
            )}
          </div>
          <div className="stat-sub">above home</div>
        </div>
        <Stat
          label="Ground speed"
          value={t ? t.groundSpeedMps.toFixed(1) : dash}
          unit="m/s"
          sub={t ? `${(t.groundSpeedMps * 3.6).toFixed(0)} km/h` : undefined}
        />
        <Stat
          label="Vertical speed"
          value={t ? `${t.verticalSpeedMps >= 0 ? '+' : ''}${t.verticalSpeedMps.toFixed(1)}` : dash}
          unit="m/s"
          sub={t ? (Math.abs(t.verticalSpeedMps) < 0.2 ? 'Holding' : t.verticalSpeedMps > 0 ? 'Climbing' : 'Descending') : undefined}
        />
        <Stat
          label="Heading"
          value={t ? t.headingDeg.toFixed(0) : dash}
          unit="°"
          sub={t ? compass(t.headingDeg) : undefined}
        />
        <div className="stat">
          <div className="stat-label">Battery</div>
          <div className="stat-value">
            {battery === null ? dash : battery.toFixed(0)}
            {battery !== null && <span className="stat-unit">%</span>}
          </div>
          {battery !== null && (
            <div className={`meter meter-${batteryStatus}`} role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(battery)} aria-label="Battery">
              <div style={{ width: `${battery}%` }} />
            </div>
          )}
        </div>
        <Stat
          label="Position"
          value={t ? t.lat.toFixed(5) : dash}
          sub={t ? t.lon.toFixed(5) : undefined}
        />
      </div>
    </section>
  );
}
