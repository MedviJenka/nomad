"""Flies routes drawn in the UI as native PX4 missions, over MAVLink via MAVSDK.

The MAVLink connection itself lives in ``VehicleLink`` (src/services/link.py), which
calls ``attach()`` once PX4 is found. All commands block and are meant for FastAPI's
threadpool (plain ``def`` endpoints).
"""
import threading
from typing import Optional
from mavsdk import System
from mavsdk.plugins.action import Action
from mavsdk.plugins.mission import Mission, MissionItem
from mavsdk.plugins.mission import MissionPlan as PX4MissionPlan
from mavsdk.plugins.mission import MissionProgress as PX4MissionProgress
from src.functions.logger import Logger
from src.schemas import MissionPlan, MissionProgress, MissionStatus


log = Logger(name='mission')


class VehicleNotLinked(RuntimeError):
    """MAVSDK has not found PX4 yet (is ``just sim`` running?)."""


def to_px4_plan(plan: MissionPlan) -> PX4MissionPlan:
    """Map the UI's route to MAVSDK mission items; unset MissionItem fields default to "PX4 decides"."""
    return PX4MissionPlan([
        MissionItem(
            latitude_deg=waypoint.lat,
            longitude_deg=waypoint.lon,
            relative_altitude_m=waypoint.alt_m,  # above home, like Telemetry.alt_m
            speed_m_s=plan.speed_mps,            # None -> NaN -> PX4 cruise speed
            is_fly_through=True,                 # don't stop at each point
        )
        for waypoint in plan.waypoints
    ])


class MissionService:

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mission: Optional[Mission] = None
        self._action: Optional[Action] = None
        self._plan: Optional[MissionPlan] = None
        self._progress: Optional[MissionProgress] = None
        self._stopped = False

    # --- lifecycle -----------------------------------------------------------

    def attach(self, system: System) -> None:
        """Create the plugins; called by ``VehicleLink`` once PX4 is found."""
        mission, action = Mission(system), Action(system)
        mission.subscribe_mission_progress(self._on_progress)
        with self._lock:
            if self._stopped:
                mission.destroy()
                action.destroy()
                return
            self._mission, self._action = mission, action

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            mission, action, self._mission, self._action = self._mission, self._action, None, None
        for plugin in (mission, action):
            if plugin is not None:
                plugin.destroy()

    def _on_progress(self, progress: PX4MissionProgress, _user_data: object) -> None:
        with self._lock:
            self._progress = MissionProgress(current=progress.current, total=progress.total) if progress.total > 0 else None

    # --- state ---------------------------------------------------------------

    @property
    def linked(self) -> bool:
        return self._mission is not None

    def progress(self) -> Optional[MissionProgress]:
        with self._lock:
            return self._progress

    def status(self) -> MissionStatus:
        with self._lock:
            return MissionStatus(plan=self._plan, progress=self._progress, linked=self._mission is not None)

    def _plugins(self) -> tuple[Mission, Action]:
        with self._lock:
            if self._mission is None or self._action is None:
                raise VehicleNotLinked('PX4 is not connected over MAVLink yet')
            return self._mission, self._action

    # --- commands (raise MissionError / ActionError when PX4 refuses) --------

    def upload(self, plan: MissionPlan) -> MissionStatus:
        mission, _ = self._plugins()
        # Must precede the upload: MAVSDK appends the RTL item while uploading, so the
        # flag only affects the *next* upload (setting it after left the drone loitering).
        mission.set_return_to_launch_after_mission(plan.return_home)
        mission.upload_mission(to_px4_plan(plan))
        with self._lock:
            self._plan = plan
        log.fire('mission uploaded', waypoints=len(plan.waypoints), return_home=plan.return_home)
        return self.status()

    def start_mission(self, armed: bool) -> MissionStatus:
        """Start, or resume after a pause. PX4 inserts the takeoff itself when starting on the ground.

        On the ground: HOLD, arm, then MISSION. PX4 refuses to arm in RTL/LAND (the mode a
        previous flight ends in), and switching to MISSION while disarmed drops back to
        LOITER, so arming there would just sit until auto-disarm.
        """
        mission, action = self._plugins()
        if not armed:
            action.hold()
            action.arm()
        mission.start_mission()
        log.fire('mission started')
        return self.status()

    def pause(self) -> MissionStatus:
        mission, _ = self._plugins()
        mission.pause_mission()
        log.fire('mission paused')
        return self.status()

    def go_home(self) -> MissionStatus:
        _, action = self._plugins()
        action.return_to_launch()
        log.fire('returning home')
        return self.status()
