import { useEffect, useRef, useState } from 'react';
import mapboxgl from 'mapbox-gl';
import 'mapbox-gl/dist/mapbox-gl.css';
import type { Feature, LineString } from 'geojson';
import type { Telemetry } from '../types/telemetry';
import type { Waypoint } from '../types/mission';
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
const ROUTE_SOURCE = 'route';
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
}

function lineGeoJSON(points: { lat: number; lon: number }[]): Feature<LineString> {
  return {
    type: 'Feature',
    properties: {},
    geometry: { type: 'LineString', coordinates: points.map((p) => [p.lon, p.lat]) },
  };
}

const trailGeoJSON = (history: Telemetry[]) => lineGeoJSON(history);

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

function addTrailLayer(map: mapboxgl.Map, history: Telemetry[]) {
  if (map.getSource(TRAIL_SOURCE)) return;
  map.addSource(TRAIL_SOURCE, { type: 'geojson', data: trailGeoJSON(history) });
  map.addLayer({
    id: 'trail-line',
    type: 'line',
    source: TRAIL_SOURCE,
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': '#4cc9f0', 'line-width': 3, 'line-opacity': 0.85 },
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
  latest, history, route, onRouteChange, planning, onPlanningChange, defaultAltM, currentIndex,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<mapboxgl.Map | null>(null);
  const markerRef = useRef<mapboxgl.Marker | null>(null);
  const homeRef = useRef<mapboxgl.Marker | null>(null);
  const waypointMarkers = useRef<mapboxgl.Marker[]>([]);
  const centered = useRef(false);
  const historyRef = useRef(history);
  historyRef.current = history;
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
      attributionControl: true,
    });
    map.addControl(new mapboxgl.NavigationControl({ visualizePitch: true }), 'top-right');
    map.addControl(new mapboxgl.ScaleControl({ unit: 'metric' }), 'bottom-left');
    // Restyling wipes custom layers; re-add them every time a style loads.
    map.on('style.load', () => {
      addDepthLayers(map, styleRef.current);
      applyTerrain(map, terrainRef.current);
      addTrailLayer(map, historyRef.current);
      addRouteLayer(map, routeRef.current);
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

    const el = document.createElement('div');
    el.className = 'drone-marker';
    el.innerHTML =
      '<svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true">' +
      '<path d="M12 2 L20 21 L12 17 L4 21 Z" /></svg>';
    markerRef.current = new mapboxgl.Marker({ element: el, rotationAlignment: 'map' })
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
    markerRef.current?.setLngLat([latest.lon, latest.lat]).setRotation(latest.headingDeg);
    if (latest.home) homeRef.current?.setLngLat([latest.home.lon, latest.home.lat]);
    // The sim's home can be anywhere (PX4_HOME_LAT/LON): jump there instead of panning across the globe.
    if (!centered.current) {
      centered.current = true;
      map.jumpTo({ center: [latest.lon, latest.lat] });
    }
    const src = map.getSource(TRAIL_SOURCE) as mapboxgl.GeoJSONSource | undefined;
    src?.setData(trailGeoJSON(history));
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
