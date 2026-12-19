#!/usr/bin/env bash
# Start the Micro XRCE-DDS Agent and PX4 SITL with an x500 quadcopter in Gazebo.
# Runs inside the `px4` container. Leaves you at the PX4 `pxh>` shell
# (try `commander takeoff`, `commander land`); Ctrl+C or `shutdown` to stop.
#
# Env overrides:
#   CAMERA          camera on the x500: none (default), front, down, gimbal, depth
#   PX4_SIM_MODEL   Gazebo model (default gz_x500; overrides CAMERA)
#   PX4_GZ_WORLD    Gazebo world (default: default)
#   HEADLESS=1      run Gazebo without its GUI window
set -euo pipefail

AGENT_LOG=/tmp/xrce-agent.log
MicroXRCEAgent udp4 -p 8888 >"${AGENT_LOG}" 2>&1 &
AGENT_PID=$!
trap 'kill "${AGENT_PID}" 2>/dev/null || true' EXIT
echo "Micro XRCE-DDS Agent started (log: ${AGENT_LOG})"

# Each camera option is a stock PX4 airframe + Gazebo model pair.
case "${CAMERA:-none}" in
    none|"") airframe=4001 model=gz_x500 ;;
    front)   airframe=4010 model=gz_x500_mono_cam ;;
    down)    airframe=4014 model=gz_x500_mono_cam_down ;;
    gimbal)  airframe=4019 model=gz_x500_gimbal ;;
    depth)   airframe=4002 model=gz_x500_depth ;;
    *) echo "Unknown CAMERA='${CAMERA}' (use none, front, down, gimbal or depth)" >&2; exit 1 ;;
esac
if [[ "${CAMERA:-none}" != none ]]; then
    echo "Camera: ${CAMERA}. Image topics: gz topic -l | grep image ; viewer: Gazebo menu > Image Display"
fi

cd /opt/PX4-Autopilot

# PX4 applies PX4_PARAM_* before the airframe script runs. When the value
# equals the stock default (e.g. NAV_DLL_ACT=0) it isn't stored, so the
# airframe's `param set-default` (x500: NAV_DLL_ACT 2) silently wins. Re-apply
# them once PX4 is up so the overrides actually stick.
(
    BIN=/opt/PX4-Autopilot/build/px4_sitl_default/bin
    cd /opt/PX4-Autopilot/build/px4_sitl_default/rootfs
    for _ in $(seq 60); do
        "${BIN}/px4-param" show -q SYS_AUTOSTART >/dev/null 2>&1 && break
        sleep 1
    done
    sleep 3  # let the startup script finish
    env | while IFS='=' read -r name value; do
        case $name in
            PX4_PARAM_*) "${BIN}/px4-param" set "${name#PX4_PARAM_}" "$value" >/dev/null 2>&1 ;;
        esac
    done
) &

PX4_SYS_AUTOSTART="${PX4_SYS_AUTOSTART:-${airframe}}" \
PX4_SIM_MODEL="${PX4_SIM_MODEL:-${model}}" \
    ./build/px4_sitl_default/bin/px4
