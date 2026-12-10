#!/usr/bin/env python3
"""Grab N frames from a camera topic and print temporal and spatial pixel statistics (debug aid)."""
import sys
import numpy as np
import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

topic = sys.argv[1] if len(sys.argv) > 1 else '/drone_1/camera/image'
n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
rclpy.init()
node = rclpy.create_node('probe_camera')
frames, stamps = [], []
node.create_subscription(Image, topic, lambda m: (frames.append(
    np.frombuffer(m.data, np.uint8).reshape(m.height, m.step)[:, :m.width * 3].astype(np.float32)),
    stamps.append(m.header.stamp.sec + m.header.stamp.nanosec * 1e-9)), qos_profile_sensor_data)
while rclpy.ok() and len(frames) < n:
    rclpy.spin_once(node, timeout_sec=0.1)
a = np.stack(frames)
print('frames', a.shape, 'stamps unique', len(set(stamps)))
print('identical consecutive frames', sum(np.array_equal(a[i], a[i + 1]) for i in range(len(a) - 1)))
print('temporal std: median %.3f  mean %.3f  (levels of 255)' % (np.median(a.std(0)), a.std(0).mean()))
d = a[1] - a[0]
print('frame diff: mean abs %.3f  std %.3f' % (np.abs(d).mean(), d.std()))
h, w = a.shape[1], a.shape[2]
patch = a[0, int(h * 0.8):int(h * 0.9), int(w * 0.1):int(w * 0.2)]
print('ground patch spatial std %.3f  mean %.1f' % (patch.std(), patch.mean()))
