"""Streams PX4 telemetry to the React UI over a WebSocket.

Run inside the px4 container (needs ROS): ``just bridge``.
"""
import rclpy
import asyncio
import threading
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from rclpy.executors import SingleThreadedExecutor
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from src.functions.logger import Logger
from src.schemas import Health
from src.services.telemetry import TelemetryNode


SEND_HZ = 20

log = Logger(name='api')


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Spin the ROS node on a background thread for the lifetime of the server."""

    rclpy.init()
    node = TelemetryNode()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    threading.Thread(target=executor.spin, name='ros-spin', daemon=True).start()
    app.state.telemetry = node

    try:
        yield
    finally:
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


app = FastAPI(title='Drone', lifespan=lifespan)


@app.get('/health')
def health() -> Health:
    _, sample = app.state.telemetry.snapshot()
    return Health(receiving=sample is not None)


@app.websocket('/ws/telemetry')
async def telemetry(ws: WebSocket) -> None:
    """Send the latest sample at up to ``SEND_HZ``, only when PX4 published something new."""
    await ws.accept()
    node: TelemetryNode = ws.app.state.telemetry
    last_seq = -1
    try:
        while True:
            seq, sample = node.snapshot()
            if sample is not None and seq != last_seq:
                await ws.send_text(sample.model_dump_json())
                last_seq = seq
            await asyncio.sleep(1 / SEND_HZ)
    except WebSocketDisconnect:
        pass
