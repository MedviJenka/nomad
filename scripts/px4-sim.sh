#!/usr/bin/env bash
# Start the Micro XRCE-DDS Agent and PX4 SITL with an x500 quadcopter in Gazebo.
# Runs inside the `px4` container. Leaves you at the PX4 `pxh>` shell
# (try `commander takeoff`, `commander land`); Ctrl+C or `shutdown` to stop.
#
# Env overrides:
#   PX4_SIM_MODEL   Gazebo model (default gz_x500)
#   PX4_GZ_WORLD    Gazebo world (default: default)
#   HEADLESS=1      run Gazebo without its GUI window
set -euo pipefail

AGENT_LOG=/tmp/xrce-agent.log
MicroXRCEAgent udp4 -p 8888 >"${AGENT_LOG}" 2>&1 &
AGENT_PID=$!
trap 'kill "${AGENT_PID}" 2>/dev/null || true' EXIT
echo "Micro XRCE-DDS Agent started (log: ${AGENT_LOG})"

cd /opt/PX4-Autopilot
PX4_SYS_AUTOSTART="${PX4_SYS_AUTOSTART:-4001}" \
PX4_SIM_MODEL="${PX4_SIM_MODEL:-gz_x500}" \
    ./build/px4_sitl_default/bin/px4
