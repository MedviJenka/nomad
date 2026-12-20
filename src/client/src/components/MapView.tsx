import { useEffect, useRef, useState } from 'react';
import mapboxgl from 'mapbox-gl';
import 'mapbox-gl/dist/mapbox-gl.css';
import type { Feature, FeatureCollection, LineString, Point } from 'geojson';
import type { Telemetry } from '../types/telemetry';
import type { Waypoint } from '../types/mission';
import type { VisionEvent } from '../types/vision';
import { MAX_WAYPOINTS } from '../types/mission';
import { HOME } from '../hooks/useTelemetry';
import { formatAltitude } from '../units';

const TOKEN = process.env.REACT_APP_MAPBOX_TOKEN;

const STYLES = {
  Dark: 'mapbox://styles/mapbox/dark-v11',
  Outdoors: 'mapbox://styles/mapbox/outdoors-v12',
  Satellite: 'mapbox://styles/mapbox/satellite-streets-v12',
  Streets: 'mapbox://styles/mapbox/streets-v12',
} as const;
type StyleName = keyof typeof STYLES;

const TRAIL_SOURCE = 'trail';
const TRAIL_SHADOW_SOURCE = 'trail-shadow';
const DRONE_SOURCE = 'drone';
const DRONE_ICON = 'drone-arrow';
const ROUTE_SOURCE = 'route';
const NO_ALERTS: VisionEvent[] = [];

// Flown-path colour: magenta like an aviation course line, or cyan.
const PATH_COLORS = { Magenta: '#ff2bd6', Cyan: '#4cc9f0' } as const;
type PathColor = keyof typeof PATH_COLORS;
const PATH_COLOR_KEY = 'map.pathColor';

function loadPathColor(): PathColor {
  try {
    const v = localStorage.getItem(PATH_COLOR_KEY);
    if (v && v in PATH_COLORS) return v as PathColor;
  } catch { /* storage blocked */ }
  return 'Magenta';
}

function savePathColor(c: PathColor) {
  try { localStorage.setItem(PATH_COLOR_KEY, c); } catch { /* storage blocked */ }
}
const DEM_SOURCE = 'mapbox-dem';
const BUILDINGS_LAYER = '3d-buildings';
const SKY_LAYER = 'sky';

// Exaggerate elevation so hills and mountains read clearly at drone zooms.
const TERRAIN_EXAGGERATION = 2.3;
const PITCH_3D = 60;
const PITCH_2D = 0;

interface Props {
  latest: Telemetry | null;
  history: Telemetry[];
  route: Waypoint[];
  onRouteChange: (route: Waypoint[]) => void;
  /** Map clicks add waypoints and markers can be dragged. */
  planning: boolean;
  onPlanningChange: (planning: boolean) => void;
  /** Altitude given to waypoints added by clicking. */
  defaultAltM: number;
  /** Index of the waypoint PX4 is flying to, highlighted on the map. */
  currentIndex: number | null;
  /** AI alerts, pinned where the drone was when each fired. */
  alerts?: VisionEvent[];
}

function lineGeoJSON(points: { lat: number; lon: number }[]): Feature<LineString> {
  return {
    type: 'Feature',
    properties: {},
    geometry: { type: 'LineString', coordinates: points.map((p) => [p.lon, p.lat]) },
  };
}

const trailShadowGeoJSON = (history: Telemetry[]) => lineGeoJSON(history);

// ~5 cm: closer samples (hovering, climbing in place) add no visible segment.
const MIN_SEGMENT_DEG = 5e-7;

/**
 * The flown path as one feature per sample-to-sample segment, each carrying its
 * start/end altitude so `line-z-offset` can lift it to the height actually flown.
 */
function trailGeoJSON(history: Telemetry[]): FeatureCollection<LineString> {
  const features: Feature<LineString>[] = [];
  let prev = history[0];
  for (let i = 1; i < history.length; i++) {
    const p = history[i];
    if (Math.abs(p.lat - prev.lat) < MIN_SEGMENT_DEG && Math.abs(p.lon - prev.lon) < MIN_SEGMENT_DEG) continue;
    features.push({
      type: 'Feature',
      properties: { a0: Math.max(0, prev.altM), a1: Math.max(0, p.altM) },
      geometry: { type: 'LineString', coordinates: [[prev.lon, prev.lat], [p.lon, p.lat]] },
    });
    prev = p;
  }
  return { type: 'FeatureCollection', features };
}

function droneGeoJSON(t: { lat: number; lon: number; altM: number; headingDeg: number }): Feature<Point> {
  return {
    type: 'Feature',
    properties: { alt: Math.max(0, t.altM), heading: t.headingDeg },
    geometry: { type: 'Point', coordinates: [t.lon, t.lat] },
  };
}

function addRouteLayer(map: mapboxgl.Map, route: Waypoint[]) {
  if (map.getSource(ROUTE_SOURCE)) return;
  map.addSource(ROUTE_SOURCE, { type: 'geojson', data: lineGeoJSON(route) });
  map.addLayer({
    id: 'route-line',
    type: 'line',
    source: ROUTE_SOURCE,
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': '#ffd166', 'line-width': 2.5, 'line-opacity': 0.9, 'line-dasharray': [2, 1.5] },
  });
}

function waypointElement(): HTMLElement {
  const el = document.createElement('div');
  el.className = 'wp-marker';
  return el;
}

// The flown path at the drone's real height above the ground, plus its
// shadow on the ground so the height reads at a glance.
function addTrailLayers(map: mapboxgl.Map, history: Telemetry[], color: PathColor) {
  if (map.getSource(TRAIL_SOURCE)) return;
  map.addSource(TRAIL_SHADOW_SOURCE, { type: 'geojson', data: trailShadowGeoJSON(history) });
  map.addLayer({
    id: 'trail-shadow',
    type: 'line',
    source: TRAIL_SHADOW_SOURCE,
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': '#000000', 'line-width': 3, 'line-opacity': 0.35, 'line-blur': 1.5 },
  });
  // lineMetrics enables `line-progress`, which interpolates each segment's altitude.
  map.addSource(TRAIL_SOURCE, { type: 'geojson', data: trailGeoJSON(history), lineMetrics: true });
  map.addLayer({
    id: 'trail-line',
    type: 'line',
    source: TRAIL_SOURCE,
    layout: {
      'line-cap': 'round',
      'line-join': 'round',
      'line-elevation-reference': 'ground',
      'line-z-offset': ['interpolate', ['linear'], ['line-progress'], 0, ['get', 'a0'], 1, ['get', 'a1']],
    },
    paint: { 'line-color': PATH_COLORS[color], 'line-width': 3, 'line-opacity': 0.9 },
  });
}

// Arrow pointing north, tinted with the theme accent; rotated by heading in the layer.
function droneIcon(): ImageData {
  const size = 60;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  ctx.scale(size / 24, size / 24);
  const path = new Path2D('M12 2 L20 21 L12 17 L4 21 Z');
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#4cc9f0';
  ctx.strokeStyle = '#0b0f14';
  ctx.lineWidth = 1.5;
  ctx.lineJoin = 'round';
  ctx.fill(path);
  ctx.stroke(path);
  return ctx.getImageData(0, 0, size, size);
}

// The drone at its altitude, with a dot on the ground beneath it.
function addDroneLayers(map: mapboxgl.Map, position: Feature<Point>) {
  if (map.getSource(DRONE_SOURCE)) return;
  if (!map.hasImage(DRONE_ICON)) map.addImage(DRONE_ICON, droneIcon(), { pixelRatio: 2 });
  map.addSource(DRONE_SOURCE, { type: 'geojson', data: position });
  map.addLayer({
    id: 'drone-shadow',
    type: 'circle',
    source: DRONE_SOURCE,
    paint: { 'circle-radius': 5, 'circle-color': '#000000', 'circle-opacity': 0.4, 'circle-blur': 0.6 },
  });
  map.addLayer({
    id: 'drone',
    type: 'symbol',
    source: DRONE_SOURCE,
    layout: {
      'icon-image': DRONE_ICON,
      'icon-rotate': ['get', 'heading'],
      'icon-rotation-alignment': 'map',
      'icon-pitch-alignment': 'map',
      'icon-allow-overlap': true,
      'icon-ignore-placement': true,
      'symbol-elevation-reference': 'ground',
    },
    paint: { 'symbol-z-offset': ['get', 'alt'] },
  });
}

// Elevation, sky and extruded buildings. Restyling wipes these, so they are
// re-added on every style load.
function addDepthLayers(map: mapboxgl.Map, style: StyleName) {
  if (!map.getSource(DEM_SOURCE)) {
    map.addSource(DEM_SOURCE, {
      type: 'raster-dem',
      url: 'mapbox://mapbox.mapbox-terrain-dem-v1',
      tileSize: 512,
      maxzoom: 14,
    });
  }

  if (!map.getLayer(SKY_LAYER)) {
    map.addLayer({
      id: SKY_LAYER,
      type: 'sky',
      paint: {
        'sky-type': 'atmosphere',
        'sky-atmosphere-sun': [0.0, 75.0],
        'sky-atmosphere-sun-intensity': 15,
      },
    });
  }

  // Haze toward the horizon gives distant ridges depth.
  const dark = style === 'Dark';
  map.setFog({
    range: [1, 12],
    color: dark ? '#1b2230' : '#dfe9f3',
    'high-color': dark ? '#0b1a33' : '#245bde',
    'horizon-blend': 0.08,
    'space-color': dark ? '#05070c' : '#9ec6ff',
    'star-intensity': dark ? 0.25 : 0,
  });

  // Street styles carry building footprints in the `composite` source.
  if (!map.getLayer(BUILDINGS_LAYER) && map.getSource('composite')) {
    const firstSymbol = map.getStyle().layers?.find((l) => l.type === 'symbol')?.id;
    map.addLayer(
      {
        id: BUILDINGS_LAYER,
        type: 'fill-extrusion',
        source: 'composite',
        'source-layer': 'building',
        filter: ['==', ['get', 'extrude'], 'true'],
        minzoom: 14,
        paint: {
          'fill-extrusion-color': dark ? '#2a3442' : '#c9ced6',
          'fill-extrusion-height': ['get', 'height'],
          'fill-extrusion-base': ['get', 'min_height'],
          'fill-extrusion-opacity': 0.8,
          'fill-extrusion-vertical-gradient': true,
        },
      },
      firstSymbol,
    );
  }
}

function applyTerrain(map: mapboxgl.Map, enabled: boolean) {
  map.setTerrain(enabled ? { source: DEM_SOURCE, exaggeration: TERRAIN_EXAGGERATION } : null);
  if (map.getLayer(BUILDINGS_LAYER)) {
    map.setLayoutProperty(BUILDINGS_LAYER, 'visibility', enabled ? 'visible' : 'none');
  }
}

export default function MapView({
  latest, history, route, onRouteChange, planning, onPlanningChange, defaultAltM, currentIndex, alerts = NO_ALERTS,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<mapboxgl.Map | null>(null);
  const homeRef = useRef<mapboxgl.Marker | null>(null);
  const waypointMarkers = useRef<mapboxgl.Marker[]>([]);
  const alertMarkers = useRef<mapboxgl.Marker[]>([]);
  const centered = useRef(false);
  const historyRef = useRef(history);
  historyRef.current = history;
  const latestRef = useRef(latest);
  latestRef.current = latest;
  // The map's listeners are registered once; they read the latest props through refs.
  const routeRef = useRef(route);
  routeRef.current = route;
  const onRouteChangeRef = useRef(onRouteChange);
  onRouteChangeRef.current = onRouteChange;
  const planningRef = useRef(planning);
  planningRef.current = planning;
  const defaultAltRef = useRef(defaultAltM);
  defaultAltRef.current = defaultAltM;

  const [follow, setFollow] = useState(true);
  const [style, setStyle] = useState<StyleName>('Dark');
  const [terrain3d, setTerrain3d] = useState(true);
  const styleRef = useRef(style);
  styleRef.current = style;
  const terrainRef = useRef(terrain3d);
  terrainRef.current = terrain3d;
  const [pathColor, setPathColor] = useState<PathColor>(loadPathColor);
  const pathColorRef = useRef(pathColor);
  pathColorRef.current = pathColor;

  // Create the map once.
  useEffect(() => {
    if (!TOKEN || !container.current) return;
    mapboxgl.accessToken = TOKEN;
    const map = new mapboxgl.Map({
      container: container.current,
      style: STYLES.Dark,
      center: [HOME.lon, HOME.lat],
      zoom: 15,
      pitch: PITCH_3D,
      maxPitch: 85,
      // Elevated lines (line-z-offset) don't render on the globe projection.
      projection: 'mercator',
      attributionControl: true,
    });
    map.addControl(new mapboxgl.NavigationControl({ visualizePitch: true }), 'top-right');
    map.addControl(new mapboxgl.ScaleControl({ unit: 'metric' }), 'bottom-left');
    // Restyling wipes custom layers; re-add them every time a style loads.
    map.on('style.load', () => {
      addDepthLayers(map, styleRef.current);
      applyTerrain(map, terrainRef.current);
      addTrailLayers(map, historyRef.current, pathColorRef.current);
      addRouteLayer(map, routeRef.current);
      const t = latestRef.current;
      addDroneLayers(map, droneGeoJSON(t ?? { ...HOME, altM: 0, headingDeg: 0 }));
    });
    // A manual drag means the user wants to look around.
    map.on('dragstart', () => setFollow(false));
    // In planning mode a click on the map (not on a marker) appends a waypoint.
    map.on('click', (e) => {
      if (!planningRef.current || routeRef.current.length >= MAX_WAYPOINTS) return;
      if ((e.originalEvent.target as HTMLElement | null)?.closest('.mapboxgl-marker')) return;
      const next = [...routeRef.current, { lat: e.lngLat.lat, lon: e.lngLat.lng, altM: defaultAltRef.current }];
      routeRef.current = next; // fast clicks can land before the re-render refreshes the ref
      onRouteChangeRef.current(next);
    });

    homeRef.current = new mapboxgl.Marker({ element: homeElement() })
      .setLngLat([HOME.lon, HOME.lat])
      .addTo(map);

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  const appliedStyle = useRef<StyleName>('Dark');
  useEffect(() => {
    if (appliedStyle.current === style) return;
    appliedStyle.current = style;
    mapRef.current?.setStyle(STYLES[style]);
  }, [style]);

  const appliedTerrain = useRef(true);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || appliedTerrain.current === terrain3d) return;
    appliedTerrain.current = terrain3d;
    if (map.isStyleLoaded()) applyTerrain(map, terrain3d);
    map.easeTo({ pitch: terrain3d ? PITCH_3D : PITCH_2D, duration: 600 });
  }, [terrain3d]);

  useEffect(() => {
    savePathColor(pathColor);
    const map = mapRef.current;
    if (map?.getLayer('trail-line')) map.setPaintProperty('trail-line', 'line-color', PATH_COLORS[pathColor]);
  }, [pathColor]);

  // Redraw the planned route: dashed line plus one numbered marker per waypoint.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    (map.getSource(ROUTE_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData(lineGeoJSON(route));

    waypointMarkers.current.forEach((m) => m.remove());
    waypointMarkers.current = route.map((w, i) => {
      const el = waypointElement();
      el.textContent = String(i + 1);
      el.title = `Waypoint ${i + 1} · ${formatAltitude(w.altM)}`;
      if (i === currentIndex) el.classList.add('wp-marker-current');
      if (planning) el.classList.add('wp-marker-editable');
      const marker = new mapboxgl.Marker({ element: el, draggable: planning })
        .setLngLat([w.lon, w.lat])
        .addTo(map);
      marker.on('dragend', () => {
        const { lat, lng } = marker.getLngLat();
        onRouteChangeRef.current(routeRef.current.map((p, j) => (j === i ? { ...p, lat, lon: lng } : p)));
      });
      return marker;
    });
  }, [route, planning, currentIndex]);

  // One "!" pin per AI alert, at the drone's position when it fired.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    alertMarkers.current.forEach((m) => m.remove());
    alertMarkers.current = alerts.flatMap((e) => {
      if (!e.position) return [];
      const el = document.createElement('div');
      el.className = `alert-marker${e.label === 'person' ? ' alert-marker-person' : ''}`;
      el.textContent = '!';
      el.title = `${e.label}${e.count > 1 ? ` ×${e.count}` : ''} · ${new Date(e.t).toLocaleTimeString()}`
        + (e.altM !== null ? ` · ${formatAltitude(e.altM)}` : '');
      return [new mapboxgl.Marker({ element: el }).setLngLat([e.position.lon, e.position.lat]).addTo(map)];
    });
  }, [alerts]);

  // Crosshair while planning, and stop following so the map stays put under the cursor.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getCanvas().style.cursor = planning ? 'crosshair' : '';
    if (planning) setFollow(false);
  }, [planning]);

  // Push each new sample to the marker, trail and camera.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !latest) return;
    (map.getSource(DRONE_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData(droneGeoJSON(latest));
    if (latest.home) homeRef.current?.setLngLat([latest.home.lon, latest.home.lat]);
    // The sim's home can be anywhere (PX4_HOME_LAT/LON): jump there instead of panning across the globe.
    if (!centered.current) {
      centered.current = true;
      map.jumpTo({ center: [latest.lon, latest.lat] });
    }
    (map.getSource(TRAIL_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData(trailGeoJSON(history));
    (map.getSource(TRAIL_SHADOW_SOURCE) as mapboxgl.GeoJSONSource | undefined)?.setData(trailShadowGeoJSON(history));
    if (follow) map.easeTo({ center: [latest.lon, latest.lat], duration: 300 });
  }, [latest, history, follow]);

  if (!TOKEN) {
    return (
      <div className="map-missing">
        <p>
          Set <code>REACT_APP_MAPBOX_TOKEN</code> in <code>src/client/.env.local</code> and
          restart <code>npm start</code>.
        </p>
      </div>
    );
  }

  return (
    <div className="map-wrap">
      <div ref={container} className="map" />
      <div className="map-toolbar">
        <div className="segmented" role="group" aria-label="Map style">
          {(Object.keys(STYLES) as StyleName[]).map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={style === name}
              onClick={() => setStyle(name)}
            >
              {name}
            </button>
          ))}
        </div>
        <div className="segmented" role="group" aria-label="Flight path colour">
          {(Object.keys(PATH_COLORS) as PathColor[]).map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={pathColor === name}
              onClick={() => setPathColor(name)}
            >
              <span className="swatch" style={{ background: PATH_COLORS[name] }} aria-hidden="true" />
              {name}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="follow"
          aria-pressed={follow}
          onClick={() => setFollow((f) => !f)}
        >
          {follow ? 'Following drone' : 'Follow drone'}
        </button>
        <button
          type="button"
          className="follow"
          aria-pressed={terrain3d}
          onClick={() => setTerrain3d((t) => !t)}
        >
          3D terrain
        </button>
        <button
          type="button"
          className="follow"
          aria-pressed={planning}
          onClick={() => onPlanningChange(!planning)}
        >
          {planning ? 'Click map to add points' : 'Plan route'}
        </button>
      </div>
    </div>
  );
}

function homeElement(): HTMLElement {
  const el = document.createElement('div');
  el.className = 'home-marker';
  el.title = 'Home';
  el.textContent = 'H';
  return el;
}
