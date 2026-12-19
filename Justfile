# Works with bash (Linux/macOS/Git Bash) and PowerShell (Windows).
# Keep one command per line: PowerShell 5.1 has no `&&`, and just stops
# a recipe at the first line that fails anyway.
set shell := ["bash", "-cu"]
set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

service := "sim"

# List recipes
default:
    @just --list


# Build (if needed) and start the container in the background
up:
    docker compose up -d {{service}}

# Open an interactive shell in the running container
shell:
    docker compose exec {{service}} bash

# Start the container, then open a shell in it
dev: up shell

# Run one command in the container, e.g. `just run ros2 topic list`
run *args:
    docker compose exec {{service}} bash -ic "{{args}}"

# Follow container logs
logs:
    docker compose logs -f {{service}}

# Show every container and its health
ps:
    docker compose ps -a

# Stop and remove all containers
down:
    docker compose down

# Rebuild the sim image from scratch without the build cache
rebuild:
    docker compose build --no-cache {{service}}

# Stop the containers and remove their volumes and locally built images
clean:
    docker compose down -v --rmi local

# --- PX4 + Gazebo simulation (Gazebo window opens on Windows via WSLg) ---

# Build the PX4 + Gazebo image (slow the first time)
px4-build:
    docker compose build px4

# Start the px4 container in the background
px4-up:
    docker compose up -d px4

# Launch PX4 SITL + Gazebo with an x500 drone; leaves you at the pxh> shell
sim: px4-up
    docker compose up -d --build
    docker compose exec px4 bash /project/scripts/px4-sim.sh

# Everything in one go: build/start the containers, run the bridge in the background,
# start the UI on http://localhost:3000 and launch the sim (leaves you at pxh>; `just down` stops all)
start:
    docker compose up -d --build px4 ui
    docker compose exec px4 bash -c "pkill -f '[u]vicorn src.api.app' || true"
    docker compose exec -d px4 bash -ic "uv sync --frozen --no-install-project --quiet && uvicorn src.api.app:app --host 0.0.0.0 --port 8000 > /tmp/bridge.log 2>&1"
    @echo "Bridge: http://localhost:8000/api/v1 (logs: just bridge-logs)  UI: http://localhost:3000 (first start takes ~1 min)"
    docker compose exec px4 bash /project/scripts/px4-sim.sh

# Follow the background bridge's log (started by `just start`)
bridge-logs:
    docker compose exec px4 tail -f /tmp/bridge.log

# Telemetry + mission API on http://localhost:8000/api/v1 (WebSocket: /api/v1/ws/telemetry); run while `just sim` is up
bridge:
    docker compose exec px4 bash -ic "uv sync --frozen --no-install-project --quiet && uvicorn src.api.app:app --host 0.0.0.0 --port 8000"

# Run the Python tests locally (Windows, Linux or macOS; no container needed)
test *args:
    uv run pytest -q {{args}}

# Open a shell in the px4 container
px4-shell:
    docker compose exec px4 bash

# --- Map UI (React dev server on http://localhost:3000) ---

# Build the UI image
ui-build:
    docker compose build ui

# Start the UI dev server in the background
ui-up:
    docker compose up -d ui

# Follow the UI dev server logs
ui-logs:
    docker compose logs -f ui

# Reinstall UI deps into the node_modules volume (after package.json changes)
ui-install:
    docker compose run --rm ui npm ci --no-audit --no-fund

# Open a shell in the ui container
ui-shell:
    docker compose exec ui bash
