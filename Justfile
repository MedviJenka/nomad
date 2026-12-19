# Works with bash (Linux/macOS/Git Bash) and PowerShell (Windows).
# Keep one command per line: PowerShell 5.1 has no `&&`, and just stops
# a recipe at the first line that fails anyway.
set shell := ["bash", "-cu"]
set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

bridge_cmd := "uv sync --frozen --no-install-project --quiet && uvicorn src.api.app:app --host 0.0.0.0 --port 8000"

# List recipes
default:
    @just --list

# --- Run ---

# Everything: containers, bridge (background), UI on :3000, then the sim at pxh> (camera: none, front, down, gimbal or depth); `just down` stops all
start camera="none":
    docker compose up -d --build px4 ui
    docker compose exec px4 bash -c "pkill -f '[u]vicorn src.api.app' || true"
    docker compose exec -d px4 bash -ic "{{bridge_cmd}} > /tmp/bridge.log 2>&1"
    @echo "Bridge: http://localhost:8000/api/v1 (logs: just bridge-logs)  UI: http://localhost:3000 (first start takes ~1 min)"
    docker compose exec -e CAMERA={{camera}} px4 bash /project/scripts/px4-sim.sh

# PX4 SITL + Gazebo with an x500 drone only (optional camera, e.g. `just sim front`); leaves you at pxh>
sim camera="none":
    docker compose up -d --build px4
    docker compose exec -e CAMERA={{camera}} px4 bash /project/scripts/px4-sim.sh

# Telemetry + mission API on http://localhost:8000/api/v1 in the foreground; run while `just sim` is up
bridge:
    docker compose exec px4 bash -ic "{{bridge_cmd}}"

# Follow the background bridge's log (started by `just start`)
bridge-logs:
    docker compose exec px4 tail -f /tmp/bridge.log

# Run the Python tests locally (no container needed), e.g. `just test -k mission`
test *args:
    uv run pytest -q {{args}}

# --- Containers (service: px4 or ui) ---

# Start containers in the background (all by default), e.g. `just up ui`
up *services:
    docker compose up -d {{services}}

# Stop and remove all containers
down:
    docker compose down

# Show every container and its health
ps:
    docker compose ps -a

# Follow a container's logs
logs service="px4":
    docker compose logs -f {{service}}

# Open a shell in a running container, e.g. `just shell ui`
shell service="px4":
    docker compose exec {{service}} bash

# Run one command in the px4 container, e.g. `just run gz topic -l`
run *args:
    docker compose exec px4 bash -ic "{{args}}"

# Build images (all by default; px4 is slow the first time), e.g. `just build ui`
build *services:
    docker compose build {{services}}

# Rebuild an image from scratch without the build cache
rebuild service="px4":
    docker compose build --no-cache {{service}}

# Reinstall UI deps into the node_modules volume (after package.json changes)
ui-install:
    docker compose run --rm ui npm ci --no-audit --no-fund

# Stop the containers and remove their volumes and locally built images
clean:
    docker compose down -v --rmi local
