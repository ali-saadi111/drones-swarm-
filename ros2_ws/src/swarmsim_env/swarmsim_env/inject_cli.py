"""Call /swarm/inject from a shell:  ros2 run swarmsim_env inject drone_3 gps_loss
                                    ros2 run swarmsim_env inject world wind speed=8 turb=moderate"""
import sys

import rclpy
from swarmsim_interfaces.srv import Inject


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith('--ros-args')]
    if len(argv) < 2:
        print(__doc__)
        sys.exit(2)
    rclpy.init()
    node = rclpy.create_node('inject_cli')
    cli = node.create_client(Inject, '/swarm/inject')
    if not cli.wait_for_service(timeout_sec=10):
        print('INJECT error: /swarm/inject not available (start tools/swarm.sh with --env)')
        sys.exit(1)
    fut = cli.call_async(Inject.Request(target=argv[0], action=argv[1], args=' '.join(argv[2:])))
    rclpy.spin_until_future_complete(node, fut, timeout_sec=20)
    r = fut.result()
    print(f"INJECT {'ok' if r and r.ok else 'FAILED'}: {r.message if r else 'timeout'}")
    node.destroy_node()
    rclpy.try_shutdown()
    sys.exit(0 if r and r.ok else 1)


if __name__ == '__main__':
    main()
