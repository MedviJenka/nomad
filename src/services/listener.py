import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from px4_msgs.msg import VehicleLocalPosition, VehicleStatus
from src.functions.logger import Logger


log = Logger(name='listener')


class DroneListener(Node):

    def __init__(self) -> None:
        super().__init__('listener')
        qos = qos_profile_sensor_data  # PX4 publishes best-effort
        self.create_subscription(VehicleLocalPosition, '/fmu/out/vehicle_local_position_v1', self.on_position, qos)
        self.create_subscription(VehicleStatus, '/fmu/out/vehicle_status_v1', self.on_status, qos)
        self.height = 0.0
        self.armed = False
        self.create_timer(1.0, self.report)

    @staticmethod
    def _to_feet(param: float | int) -> float | int:
        return param * 3.28084

    def on_position(self, message: VehicleLocalPosition) -> None:
        self.height = max(0.0, -message.z)

    def on_status(self, message: VehicleStatus) -> None:
        self.armed = message.arming_state == VehicleStatus.ARMING_STATE_ARMED

    def report(self) -> None:
        self.get_logger().info(f'HEIGHT: {self._to_feet(param=self.height):5.1f} ft\nARMED: {self.armed}')


if __name__ == '__main__':
    rclpy.init()
    rclpy.spin(DroneListener())
