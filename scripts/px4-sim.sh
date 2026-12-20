#!/usr/bin/env bash
# Start the Micro XRCE-DDS Agent and PX4 SITL with an x500 quadcopter in Gazebo.
# Runs inside the `px4` container. Leaves you at the PX4 `pxh>` shell
# (try `commander takeoff`, `commander land`); Ctrl+C or `shutdown` to stop.
#
# Env overrides:
#   CAMERA          camera on the x500: none (default), patrol, front, down, gimbal, depth
#                   patrol = our tilted camera (sim/models/x500_patrol) in the patrol world,
#                   with people and cars for the AI detector
#   PX4_SIM_MODEL   Gazebo model (default gz_x500; overrides CAMERA)
#   PX4_GZ_WORLD    Gazebo world (default: default, or patrol with CAMERA=patrol)
#   HEADLESS=1      run Gazebo without its GUI window
set -euo pipefail

PROJECT_SIM=/project/sim
PX4_GZ=/opt/PX4-Autopilot/Tools/simulation/gz

AGENT_LOG=/tmp/xrce-agent.log
MicroXRCEAgent udp4 -p 8888 >"${AGENT_LOG}" 2>&1 &
AGENT_PID=$!
trap 'kill "${AGENT_PID}" 2>/dev/null || true' EXIT
echo "Micro XRCE-DDS Agent started (log: ${AGENT_LOG})"

# Each camera option is a PX4 airframe + Gazebo model pair (all stock except patrol).
world=default
case "${CAMERA:-none}" in
    none|"") airframe=4001 model=gz_x500 ;;
    patrol)  airframe=4010 model=gz_x500_patrol world=patrol ;;
    front)   airframe=4010 model=gz_x500_mono_cam ;;
    down)    airframe=4014 model=gz_x500_mono_cam_down ;;
    gimbal)  airframe=4019 model=gz_x500_gimbal ;;
    depth)   airframe=4002 model=gz_x500_depth ;;
    *) echo "Unknown CAMERA='${CAMERA}' (use none, patrol, front, down, gimbal or depth)" >&2; exit 1 ;;
esac
if [[ "${CAMERA:-none}" != none ]]; then
    echo "Camera: ${CAMERA}. Live view + AI detection: dashboard Camera panel. Topics: gz topic -l | grep image"
fi

# Our models and worlds (sim/): PX4 spawns vehicles and loads worlds by file path from its
# own dirs, so link ours in.
for dir in "${PROJECT_SIM}"/models/*/; do
    ln -sfn "${dir%/}" "${PX4_GZ}/models/$(basename "${dir}")"
done
for sdf in "${PROJECT_SIM}"/worlds/*.sdf; do
    ln -sf "${sdf}" "${PX4_GZ}/worlds/$(basename "${sdf}")"
done

# PX4 waits only 30 s for the world to load, so fetch its Gazebo Fuel models first
# (once: they're cached in the gz-fuel volume). Mesh and actor-skin URLs (.../tip/files/...)
# point into a model, so download that model.
world_file="${PX4_GZ}/worlds/${PX4_GZ_WORLD:-${world}}.sdf"
{ grep -o 'https://fuel\.gazebosim\.org[^<]*' "${world_file}" 2>/dev/null || true; } \
    | sed -E 's#/(tip|[0-9]+)/files/.*##' | sort -u | while read -r uri; do
    marker="${HOME}/.gz/fuel/.downloaded-$(echo "${uri}" | md5sum | cut -c1-12)"
    [[ -f "${marker}" ]] && continue
    echo "Downloading Fuel model: ${uri##*/}"
    if gz fuel download -u "${uri}" >/dev/null 2>&1; then
        mkdir -p "$(dirname "${marker}")" && touch "${marker}"
    else
        echo "  could not download ${uri##*/} (offline?); the world loads without it" >&2
    fi
done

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
PX4_GZ_WORLD="${PX4_GZ_WORLD:-${world}}" \
PX4_SIM_MODEL="${PX4_SIM_MODEL:-${model}}" ./build/px4_sitl_default/bin/px4
