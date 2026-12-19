import { useMemo, useRef, useState, type PointerEvent } from 'react';
import type { Telemetry } from '../types/telemetry';
import { formatAltitude, toFeet } from '../units';

const W = 324;
const H = 150;
const PAD = { top: 12, right: 36, bottom: 22, left: 36 };
const WINDOW_S = 120;

interface Props {
  history: Telemetry[];
}

/** Altitude over the last two minutes, with a hover crosshair. */
export default function AltitudeChart({ history }: Props) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [hoverX, setHoverX] = useState<number | null>(null);

  const now = history.length ? history[history.length - 1].t : 0;
  const maxAlt = useMemo(() => {
    const top = history.reduce((m, p) => Math.max(m, p.altM), 0);
    return Math.max(10, Math.ceil(top / 10) * 10);
  }, [history]);

  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (t: number) => PAD.left + innerW * (1 - (now - t) / (WINDOW_S * 1000));
  const y = (alt: number) => PAD.top + innerH * (1 - alt / maxAlt);

  const path = history
    .filter((p) => now - p.t <= WINDOW_S * 1000)
    .map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.altM).toFixed(1)}`)
    .join('');

  const yTicks = [0, maxAlt / 2, maxAlt];
  const xTicks = [120, 60, 0];

  let hovered: Telemetry | null = null;
  if (hoverX !== null && history.length) {
    hovered = history.reduce((best, p) =>
      Math.abs(x(p.t) - hoverX) < Math.abs(x(best.t) - hoverX) ? p : best,
    );
  }

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect) return;
    const px = ((e.clientX - rect.left) / rect.width) * W;
    setHoverX(px >= PAD.left && px <= W - PAD.right ? px : null);
  };

  return (
    <figure className="chart">
      <figcaption>
        <span className="chart-title">Altitude</span>
        <span className="chart-sub">above home · m (left) / ft (right) · last 2 min</span>
      </figcaption>
      <div className="chart-body">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${W} ${H}`}
          role="img"
          aria-label={`Altitude chart, currently ${formatAltitude(history.length ? history[history.length - 1].altM : 0)}`}
          onPointerMove={onMove}
          onPointerLeave={() => setHoverX(null)}
        >
          {yTicks.map((v) => (
            <g key={v}>
              <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
              <text className="tick" x={PAD.left - 6} y={y(v)} textAnchor="end" dominantBaseline="middle">
                {v}
              </text>
              <text className="tick" x={W - PAD.right + 6} y={y(v)} textAnchor="start" dominantBaseline="middle">
                {toFeet(v).toFixed(0)}
              </text>
            </g>
          ))}
          {xTicks.map((s) => (
            <text key={s} className="tick" x={x(now - s * 1000)} y={H - 6} textAnchor={s === 120 ? 'start' : s === 0 ? 'end' : 'middle'}>
              {s === 0 ? 'now' : `-${s}s`}
            </text>
          ))}
          <path className="series" d={path} />
          {hovered && (
            <g>
              <line className="crosshair" x1={x(hovered.t)} x2={x(hovered.t)} y1={PAD.top} y2={H - PAD.bottom} />
            </g>
          )}
        </svg>
        {hovered && (
          <div
            className="tooltip"
            style={{ left: `${(x(hovered.t) / W) * 100}%` }}
          >
            <strong>{formatAltitude(hovered.altM)}</strong>
            <span>{Math.round((now - hovered.t) / 1000)}s ago · {hovered.mode}</span>
          </div>
        )}
      </div>
    </figure>
  );
}
