import { useEffect, useState } from 'react';
import './App.css';
import MapView from './components/MapView';
import TelemetryPanel from './components/TelemetryPanel';
import AltitudeChart from './components/AltitudeChart';
import RoutePanel from './components/RoutePanel';
import CameraPanel from './components/CameraPanel';
import { useTelemetry } from './hooks/useTelemetry';
import { useVision } from './hooks/useVision';
import { getMission } from './api/mission';
import type { Waypoint } from './types/mission';

const DEFAULT_ALT_M = 30;

function App() {
  const { latest, history, source, connection } = useTelemetry();
  const [route, setRoute] = useState<Waypoint[]>([]);
  const [planning, setPlanning] = useState(false);
  const [defaultAltM, setDefaultAltM] = useState(DEFAULT_ALT_M);

  const live = source === 'live' && connection === 'open';
  const vision = useVision(source === 'live');
  const progress = latest?.mission ?? null;
  // Only while flying: after Home or a landing PX4 keeps reporting the interrupted index.
  const currentIndex = latest?.armed && progress && progress.current < progress.total ? progress.current : null;

  // After a reload mid-flight, redraw the route the bridge last uploaded.
  useEffect(() => {
    if (source !== 'live') return;
    let cancelled = false;
    getMission()
      .then((status) => {
        if (!cancelled && status.plan) setRoute((current) => (current.length ? current : status.plan!.waypoints));
      })
      .catch(() => { /* bridge not up yet: nothing to restore */ });
    return () => { cancelled = true; };
  }, [source]);

  return (
    <div className="app">
      <header className="topbar">
        <h1>Drone dashboard</h1>
        <span className="topbar-sub">PX4 · x500 · AI patrol</span>
      </header>
      <main className="layout">
        <MapView
          latest={latest}
          history={history}
          route={route}
          onRouteChange={setRoute}
          planning={planning}
          onPlanningChange={setPlanning}
          defaultAltM={defaultAltM}
          currentIndex={currentIndex}
          alerts={vision.events}
        />
        <aside className="side">
          <CameraPanel vision={vision} live={source === 'live'} />
          <RoutePanel
            route={route}
            onRouteChange={setRoute}
            planning={planning}
            onPlanningChange={setPlanning}
            defaultAltM={defaultAltM}
            onDefaultAltChange={setDefaultAltM}
            latest={latest}
            live={live}
          />
          <TelemetryPanel latest={latest} source={source} connection={connection} />
          <AltitudeChart history={history} />
        </aside>
      </main>
    </div>
  );
}

export default App;
