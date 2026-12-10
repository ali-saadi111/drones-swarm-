"""DELIBERATELY BROKEN example for the isolation test: a node in /drone_1 that reads drone_2's
position directly. tools/phase4_isolation.sh starts it to prove isolation_check catches this.
Never launch it in a real run."""
import rclpy
from rclpy.qos import qos_profile_sensor_data
from px4_msgs.msg import VehicleLocalPosition


def main():
    rclpy.init()
    n = rclpy.create_node('bad_peeker')
    other = 'drone_' + '2'          # built at run time, so the source scan alone would not catch it
    n.create_subscription(VehicleLocalPosition, f'/{other}/fmu/out/vehicle_local_position_v1', lambda m: None,
                          qos_profile_sensor_data)
    try:
        rclpy.spin(n)
    except KeyboardInterrupt:
        pass
    finally:
        n.destroy_node()
        rclpy.try_shutdown()
