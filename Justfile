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

# Stop and remove all containers (including px4)
down:
    docker compose --profile px4 down

# Rebuild from scratch without the build cache
rebuild:
    docker compose build --no-cache

# Stop the containers and remove their volumes and locally built images
clean:
    docker compose --profile px4 down -v --rmi local

# --- PX4 + Gazebo simulation (Gazebo window opens on Windows via WSLg) ---

# Build the PX4 + Gazebo image (slow the first time)
px4-build:
    docker compose --profile px4 build px4

# Start the px4 container in the background
px4-up:
    docker compose --profile px4 up -d px4

# Launch PX4 SITL + Gazebo with an x500 drone; leaves you at the pxh> shell
sim: px4-up
    docker compose exec px4 bash /project/scripts/px4-sim.sh

# Run the drone listener next to the simulator (in another terminal)
listen:
    docker compose exec px4 bash -ic "python -m src.services.listener"

# Open a shell in the px4 container
px4-shell:
    docker compose exec px4 bash
