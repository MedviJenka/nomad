# uav-ops

A containerised drone simulation stack: **PX4 SITL + Gazebo Harmonic** flying an
x500 quadcopter, a **FastAPI bridge** that streams vehicle state over a WebSocket (via
**ROS 2 Jazzy**) and flies routes as native PX4 missions (via **MAVSDK** over MAVLink),
and a **React + Mapbox** dashboard where you watch the drone live on a 3D map and plan
routes by clicking on it.

```
┌──────────────────────────── px4 container ────────────────────────────┐
│                                                                        │
│  PX4 SITL ──uXRCE-DDS (udp 8888)──► Micro XRCE-DDS Agent               │
│  + Gazebo (x500)                         │ ROS 2 topics /fmu/out/*     │
│     ▲                                    ▼                             │
│     │                        TelemetryNode (rclpy) ──┐                 │
│     │ MAVLink (udp 14540)                            ▼                 │
│     └──────────────────────► MissionService ──► FastAPI /api/v1  :8000 ┼──┐
│                              (MAVSDK)                                  │  │ WS telemetry @ ≤20 Hz
└────────────────────────────────────────────────────────────────────────┘  │ + REST mission commands
                                                                            ▼
                                        ui container: React dashboard :3000
                                        (3D map, trail, route planner, telemetry, altitude chart)
```

## Requirements

- **Windows 11 with Docker Desktop (WSL 2 backend)**. The `px4` service shows the
  Gazebo window through WSLg and uses the WSL GPU (`/dev/dxg`, D3D12). Mesa is told to
  render on an NVIDIA adapter (`MESA_D3D12_DEFAULT_ADAPTER_NAME` in `compose.yaml`);
  change or remove that line on other hardware.
- [`just`](https://github.com/casey/just) (recipes work in bash and PowerShell).
- A [Mapbox](https://account.mapbox.com/) public token (`pk.*`).
- Several GB of disk: the `px4` image builds PX4 and the DDS agent from source.

## Setup

```bash
cp .env.example .env                              # backend / container env
cp src/client/.env.example src/client/.env.local  # UI env
```

| File | Variable | Purpose |
|---|---|---|
| `.env` | `API_VERSION` | **Required.** API prefix: every endpoint is served under `/api/<API_VERSION>`, e.g. `v1`. |
| `.env` | `ENV` | **Required.** Environment name, e.g. `dev`. |
| `.env` | `MAPBOX_PUBLIC_TOKEN` | **Required.** `settings.py` won't load without it, so the bridge won't start. |
| `.env` | `LOGFIRE_TOKEN` | Optional. Sends logs to Logfire; when empty, logs go to `.logs/drone.log` (rotating). |
| `.env` | `ENVIRONMENT` | Optional, default `development` (Logfire environment tag). |
| `src/client/.env.local` | `REACT_APP_MAPBOX_TOKEN` | Mapbox token for the map. |
| `src/client/.env.local` | `REACT_APP_TELEMETRY_WS` | WebSocket URL for live data: `ws://localhost:8000/api/v1/ws/telemetry`. **Leave it unset to run the UI on a built-in simulated flight**; you can still draw routes but not fly them. |
| `src/client/.env.local` | `REACT_APP_API_URL` | Optional. Mission API root, default `http://localhost:8000/api/v1`. The version must match `API_VERSION`. |

The UI dev server reads `.env.local` only at startup, so run `docker compose restart ui`
after changing it.

`PX4_HOME_LAT` / `PX4_HOME_LON` / `PX4_HOME_ALT` in `.env` set where the simulated
drone starts. PX4 SITL reads them from the container environment. Leave them empty for
PX4's default home: Zurich, 47.3977° N, 8.5456° E.

## Running

One command:

```bash
just start    # containers + bridge (background) + dashboard + PX4 SITL/Gazebo → pxh> shell
just down     # stop everything when done
```

`just start` serves the API on http://localhost:8000/api/v1 (log: `just bridge-logs`) and the
dashboard on http://localhost:3000. Leaving `pxh>` (`shutdown` or Ctrl+C) stops the sim; the
bridge and UI keep running until `just down`. To run the pieces separately instead, use three
terminals: `just sim`, `just bridge`, `just up ui`.

### Flying a route

1. In the dashboard, press **Plan route** (on the map toolbar or in the Route panel).
2. Click the map to add waypoints. Drag a marker to move it. In the panel you can set
   each point's altitude (m / ft), reorder points with ↑/↓ or remove them with ✕.
3. Optionally set a cruise speed and untick **Return home after last point**.
4. Press **Fly route**. The bridge uploads the route to PX4 as a mission, arms, and
   starts it. PX4 takes off by itself, flies the points (the current one is highlighted)
   and, by default, returns home and lands.
5. While flying: **Pause** holds position, **Resume** continues, and **Home** flies
   straight back and lands.

Every waypoint must be within 2 km of home, at 2–120 m above home, with at most 50
points; both the UI and the API check this. PX4 keeps flying the mission even if the
bridge or browser goes away.

### Flying from the PX4 shell

You can also fly from the `pxh>` shell:

```
pxh> commander takeoff
pxh> commander land
```

### Camera

Pass a camera to `just sim` or `just start` to fly a camera-equipped x500:

| Option | Model | Camera |
|---|---|---|
| `none` (default) | `x500` | none |
| `patrol` | `x500_patrol` (ours, `sim/models/`) | forward RGB tilted 35° down, 640×480 @ 15 Hz, in the `patrol` world with people and cars. **Use this for AI detection.** |
| `front` | `x500_mono_cam` | forward-facing RGB |
| `down` | `x500_mono_cam_down` | downward-facing RGB (mapping / survey) |
| `gimbal` | `x500_gimbal` | RGB on a 3-axis gimbal |
| `depth` | `x500_depth` | OAK-D Lite RGB + depth |

```bash
just sim front       # or: just start down
```

The bridge picks up any of these camera feeds by itself and shows it in the dashboard's
**Camera** panel, with AI detections drawn on it. In Gazebo you can also open
**Image Display** from the ⋮ plugin menu, or list topics with `just run gz topic -l`
(look for `.../image`).

### AI patrol demo

```bash
just start patrol
```

1. The `patrol` world (`sim/worlds/patrol.sdf`) is PX4's default world plus a small town
   from Gazebo Fuel: roads with zebra crossings, houses, apartments, a school, fire and
   police stations, a gas station, a farm with horses and farm animals, trees, street
   lamps, parked and stopped vehicles (cars, SUVs, pickups, a bus, an ambulance, a fire
   truck), standing people and two pedestrians walking loops. Closest to takeoff: a parking
   lot ~35 m north and intruders ~40 m north-east and ~45 m east (the map is in the file's
   header comment). The first start downloads ~40 models into the `gz-fuel` volume, which
   takes a few minutes.
2. Plan a route over them at **10–20 m** (lower means bigger targets), e.g. north to the
   parking lot, then east, and press **Fly route**.
3. The **Camera** panel shows the live feed with boxes. People and vehicles that stay in
   view for 2 frames raise an **alert**: a snapshot, the time and the drone's position and
   altitude. A "!" pin then appears on the map. The same class alerts again only after it
   has been out of view for 10 s.

How it works (`src/services/camera.py`, `src/services/vision.py`):

- The bridge reads raw frames straight off Gazebo's transport (gz-transport Python
  bindings, same container), so it needs no ROS bridge or video encoder.
- **Detector:** YOLOX-tiny (COCO, **Apache-2.0**, so it is fine in a closed commercial
  product, unlike AGPL Ultralytics YOLO). It runs on the CPU with OpenCV DNN, ~60–80 ms per
  frame, giving ~10 fps. It only reports `person`, `bicycle`, `car`, `motorcycle`, `bus`
  and `truck` (COCO labels SUVs "truck").
- The model (20 MB) is downloaded on the first bridge start into `.models/` (gitignored)
  and checked against a pinned SHA-256. Without network the video still streams, just
  without AI.
- Alerts are kept in memory (last 50) and are lost when the bridge restarts.
- Limits: 416 px model input, so a person needs to be roughly 15+ px tall in the frame.
  From ~30 m away vehicles are found reliably and people only sometimes.

On a real drone, `CameraService` is the piece to swap for an RTSP/GStreamer reader. The
detector and alerts stay the same, and a Jetson/Hailo accelerator (or a bigger YOLOX)
buys range.

`shutdown` or Ctrl+C stops PX4. Set `HEADLESS=1` to run Gazebo without a window, and
`PX4_SIM_MODEL` / `PX4_GZ_WORLD` to pick another model or world (see
`scripts/px4-sim.sh`).

The first `just sim` builds the `px4` image and takes a long time; run `just build px4`
ahead of time if you prefer.

### Just recipes

| Recipe | What it does |
|---|---|
| `just` | List recipes |
| `just start [camera]` | Everything: containers, bridge in the background, dashboard, then the sim |
| `just sim [camera]` | Start `px4` and launch PX4 SITL + Gazebo (x500), optionally with a camera |
| `just bridge` | Run the FastAPI bridge (telemetry + missions) in the foreground inside `px4` |
| `just bridge-logs` | Follow the background bridge's log |
| `just test` | Run the Python tests locally, e.g. `just test -k mission` |
| `just up [services]` / `down` / `ps` | Start (all by default) / stop and remove / list containers and health |
| `just logs [service]` / `shell [service]` | Follow logs / open a shell (`px4` by default, or `ui`) |
| `just run <cmd>` | Run a command in `px4`, e.g. `just run gz topic -l` |
| `just build [services]` / `rebuild [service]` | Build images / rebuild one without cache |
| `just ui-install` | Reinstall UI deps into the `node_modules` volume after `package.json` changes |
| `just clean` | Remove containers, volumes and locally built images |

## API

Served by `src/api/app.py` on port 8000 (bound to `127.0.0.1` only). Every route lives
under `/api/{API_VERSION}`; the examples use `v1`. JSON fields are camelCase on the wire
(`src/schemas/base.py`). CORS allows the dev UI (`http://localhost:3000`).

### `GET /api/v1/health`

```json
{ "receiving": true, "vehicleLink": true }
```

`receiving` becomes `true` once PX4 has a valid global position fix. `vehicleLink`
becomes `true` once MAVSDK has found PX4 over MAVLink; mission commands need it. The
bridge can be started before or after the sim and links up when PX4 appears.

### Missions

| Method | Path | Does |
|---|---|---|
| `GET`  | `/api/v1/mission` | Last uploaded plan, its progress, and `linked` (the UI uses it to redraw the route after a reload) |
| `POST` | `/api/v1/mission` | Upload a plan, replacing the previous one |
| `POST` | `/api/v1/mission/start` | Arm if needed and start the mission; after a pause, resume it |
| `POST` | `/api/v1/mission/pause` | Hold position |
| `POST` | `/api/v1/mission/home` | Return to launch: fly home and land |

Upload body:

```json
{
  "waypoints": [
    { "lat": 47.3983, "lon": 8.5456, "altM": 30 },
    { "lat": 47.3983, "lon": 8.5462, "altM": 40 }
  ],
  "speedMps": 8,
  "returnHome": true
}
```

- `altM` is metres above home (2–120).
- `speedMps` (1–15) is optional; `null` means PX4's default cruise speed.
- `returnHome` defaults to `true`.
- You can send 1–50 waypoints, each within 2 km of PX4's home.

Every command returns the same body as `GET /mission`:
`{ "plan": …, "progress": { "current": 1, "total": 2 } | null, "linked": true }`.

| Status | When |
|---|---|
| `422` | Invalid plan, or a waypoint too far from home |
| `503` | No MAVLink link to PX4 yet, or no home position yet |
| `409` | PX4 refused the command (`detail` gives the reason, e.g. `PX4 refused: COMMAND_DENIED`), or `/mission/home` while the drone isn't armed |

How the backend flies it (`src/services/mission.py`): MAVSDK 4's native binding listens on
UDP 14540 inside the `px4` container. PX4 SITL's API/offboard MAVLink link already sends
there, so no port needs publishing. The route becomes PX4 mission items: fly-through,
altitude relative to home, optional speed. On the ground, `start` switches to HOLD,
arms, then starts the mission. It goes through HOLD because PX4 won't arm in RTL/LAND,
the mode a previous flight ends in.

Try it with curl:

```bash
curl -X POST localhost:8000/api/v1/mission -H 'Content-Type: application/json' \
     -d '{"waypoints":[{"lat":47.3983,"lon":8.5456,"altM":30}]}'
curl -X POST localhost:8000/api/v1/mission/start
curl -X POST localhost:8000/api/v1/mission/home
```

### `WS /api/v1/ws/telemetry`

Pushes the latest sample at up to 20 Hz, only when PX4 has published something new.
Fields are camelCase on the wire (`src/schemas/base.py`):

```json
{
  "t": 1766102400000,
  "lat": 47.397742,
  "lon": 8.545594,
  "altM": 12.4,
  "headingDeg": 87.2,
  "groundSpeedMps": 3.1,
  "verticalSpeedMps": 0.4,
  "armed": true,
  "mode": "TAKEOFF",
  "batteryPct": 96.5,
  "home": { "lat": 47.397742, "lon": 8.545594 },
  "mission": { "current": 0, "total": 3 }
}
```

| Field | Source / meaning |
|---|---|
| `t` | Unix time, ms |
| `lat`, `lon` | `VehicleGlobalPosition` |
| `altM` | Height above home in metres (`-VehicleLocalPosition.z`, NED) |
| `headingDeg` | 0–360, clockwise from true north |
| `groundSpeedMps` | Horizontal speed, `hypot(vx, vy)` |
| `verticalSpeedMps` | Positive = climbing |
| `armed` | `VehicleStatus.arming_state` |
| `mode` | PX4 navigation state name, e.g. `MISSION`, `LAND`, `POSCTL` |
| `batteryPct` | `BatteryStatus.remaining × 100`, `null` when unknown |
| `home` | Local-frame origin (where `altM = 0`), `null` until set |
| `mission` | Index of the waypoint being flown to and the route length (`current == total` once finished); `null` before a mission is known |

### Camera + AI vision

| Method | Path | Does |
|---|---|---|
| `GET` | `/api/v1/camera/stream` | Annotated camera feed as MJPEG (`multipart/x-mixed-replace`); use it directly as `<img src>` |
| `WS`  | `/api/v1/ws/vision` | `{ t, cameraOnline, detectorReady, fps, detections: [{ label, score, box: {x, y, w, h} }], lastEventId }` at 5 Hz; boxes are fractions of the frame |
| `GET` | `/api/v1/vision/events` | Alerts, newest first: `{ id, t, label, score, count, position: {lat, lon}, altM }` |
| `GET` | `/api/v1/vision/events/{id}/snapshot` | The annotated JPEG that triggered the alert (`404` once it has been dropped) |

The stream never ends on its own, so the bridge runs with
`--timeout-graceful-shutdown 2`; otherwise an open dashboard would block shutdown.

The schemas live in `src/schemas/` (`telemetry.py`, `mission.py`, `vision.py`) and must stay in sync
with `src/client/src/types/` (`telemetry.ts`, `mission.ts`). Samples that fail validation
are dropped (with a throttled warning).

## Dashboard

`src/client` is a Create React App (TypeScript, React 19, mapbox-gl 3):

- **Camera panel** (`CameraPanel.tsx`, `hooks/useVision.ts`) — live annotated feed, what's
  in view right now, and the alert list with snapshots (click to open full size). Live
  feed only.
- **Map** (`MapView.tsx`) — follows the drone and draws its trail. AI alerts show as "!"
  pins (red: person, amber: vehicle). It has a 2D/3D toggle
  with exaggerated terrain and 3D buildings, and Dark / Outdoors / Satellite / Streets
  styles. In planning mode it also shows numbered, draggable waypoint markers on a
  dashed route line.
- **Route panel** (`RoutePanel.tsx`) — edits the waypoint list, speed and return-home
  setting. Its buttons (Fly route, Pause, Resume, Home, Clear) call `src/api/mission.ts`,
  and it shows progress such as "Waypoint 2 / 5".
- **Telemetry panel** (`TelemetryPanel.tsx`) — altitude, speeds, heading, mode, armed,
  battery, and whether the feed is live or simulated.
- **Altitude chart** (`AltitudeChart.tsx`) — last two minutes, with hover crosshair.

Altitude is always shown as metres and feet (`src/units.ts`).

## Project layout

```
.
├── compose.yaml          # services: px4, ui
├── Dockerfile            # targets: base → sim (ROS 2 + px4_msgs + uv venv) → px4 (PX4 + Gazebo + DDS agent)
├── Justfile              # task runner
├── pyproject.toml        # Python deps (uv); uv.lock resolves for linux/x86_64
├── settings.py           # pydantic-settings config from .env
├── scripts/px4-sim.sh    # starts DDS agent + PX4 SITL, re-applies PX4_PARAM_* overrides
├── sim/                  # our Gazebo assets, linked into PX4 at sim start
│   ├── models/x500_patrol/   # x500 + tilted 640x480 patrol camera
│   └── worlds/patrol.sdf     # default world + a small town: buildings, vehicles, people, animals (Gazebo Fuel)
├── tests/                # pytest: schemas, MAVSDK mapping, HTTP layer (`just test`)
└── src/
    ├── api/app.py            # FastAPI app under /api/{API_VERSION}: health, telemetry WS, missions
    ├── services/telemetry.py # TelemetryNode: subscribes to PX4 topics, maps them to Telemetry
    ├── services/mission.py   # MissionService: MAVSDK link to PX4; upload/start/pause/home
    ├── services/camera.py    # CameraService: newest frame from Gazebo (gz-transport)
    ├── services/vision.py    # YOLOX detector, alert tracker, annotated MJPEG
    ├── schemas/              # wire-format pydantic models (telemetry, mission, geo)
    ├── functions/logger.py   # Logfire or rotating-file logging
    ├── functions/geo.py      # haversine distance (waypoint range check)
    └── client/               # React dashboard (own Dockerfile)
```

## Notes

- **Python runs in the containers only.** `rclpy` and `px4_msgs` aren't on PyPI; they
  come from the image (`/opt/ros/jazzy`, `/root/ws/install`). The uv venv lives at
  `/opt/venv`, uses ROS's Python 3.12 and is created with `--system-site-packages`.
  The host's `.venv` is masked by a volume so a Windows venv never leaks in.
- **PX4 topics are best-effort**, so subscribers use `qos_profile_sensor_data`. Topic
  names get a `_vN` suffix from each message's `MESSAGE_VERSION`
  (e.g. `/fmu/out/vehicle_status_v1`).
- **No ground station is connected**, so `NAV_DLL_ACT=0` and `COM_DL_LOSS_T=60` are set
  via `PX4_PARAM_*` to keep a missing GCS link from blocking arming. `px4-sim.sh`
  re-applies them after boot because the x500 airframe's defaults would otherwise win.
- **Tests run in the `px4` container**, because `mavsdk` loads a Linux library and the app
  imports `rclpy`. `just test` turns off pytest plugin autoload, since ROS's system-wide
  `launch_testing` plugin breaks on pytest 9. UI tests:
  `docker compose run --rm -e CI=true ui npm test`.
- Ports 8000 and 3000 are published on `127.0.0.1` only.
- The UI dev server polls for file changes (`WATCHPACK_POLLING`), since Windows bind
  mounts don't emit file events.

## Versions

ROS 2 Jazzy (`osrf/ros:jazzy-desktop`), PX4 `v1.17.0`, `px4_msgs` `release/1.17`,
Micro XRCE-DDS Agent `v2.4.3`, MAVSDK (Python, native binding) `4.6`, uv `0.13.17`, Node 24.
