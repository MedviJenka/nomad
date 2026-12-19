"""The one MAVLink connection to PX4, shared by the telemetry and mission services.

PX4 SITL's "API/Offboard" MAVLink link sends to UDP 14540 on localhost, so this
must run where PX4 runs (the bridge does: ``just bridge``).
"""
import threading
from typing import Callable, Optional
from mavsdk import ComponentType, Configuration, ConnectionResult, Mavsdk, System
from src.functions.logger import Logger


MAVLINK_URL = 'udpin://0.0.0.0:14540'

log = Logger(name='link')

OnLinked = Callable[[System], None]


class VehicleLink:
    """Opens the MAVLink port and hands PX4's ``System`` to every listener once it shows up."""

    def __init__(self, url: str = MAVLINK_URL) -> None:
        self._url = url
        self._mavsdk: Optional[Mavsdk] = None
        self._wait_handle = None
        self._listeners: tuple[OnLinked, ...] = ()

    def start(self, *listeners: OnLinked) -> None:
        """Wait for PX4 in the background, so the bridge may start before the sim."""
        self._listeners = listeners
        self._mavsdk = Mavsdk(Configuration.create_with_component_type(ComponentType.GROUND_STATION))
        result = self._mavsdk.add_any_connection(self._url)
        if result != ConnectionResult.SUCCESS:
            raise RuntimeError(f'MAVSDK could not open {self._url}: {result.name}')
        self._wait_handle = self._mavsdk.first_autopilot_async(-1, self._on_autopilot)  # -1: wait forever
        log.fire('waiting for PX4', url=self._url)

    def _on_autopilot(self, system: Optional[System]) -> None:
        # Runs on MAVSDK's callback thread: hand off, so plugin setup can't block that thread.
        if system is not None:
            threading.Thread(target=self._attach, args=(system,), name='mavsdk-attach', daemon=True).start()

    def _attach(self, system: System) -> None:
        for listener in self._listeners:
            listener(system)
        log.fire('linked to PX4')

    def stop(self) -> None:
        """Call after the listeners have released their plugins."""
        if self._mavsdk is not None and self._wait_handle is not None:
            self._mavsdk.cancel_first_autopilot(self._wait_handle)
        if self._mavsdk is not None:
            self._mavsdk.destroy()
            self._mavsdk = None
