"""The one control point for weather, failures, battery and comms (Phase 4).

Service  /swarm/inject  (swarmsim_interfaces/Inject: target, action, args -> ok, message)
Topics   /swarm/env_state  std_msgs/String JSON, latched: everything currently in effect
         /swarm/events     std_msgs/String JSON, one per injection (dashboard alerts, logs)

Where each action ends up (support matrix: docs/FAILURES.md):
  wind, gusts, turbulence, reduced thrust ... Gazebo plugin SwarmEffects (custom, sim/gz_plugins)
  motor_off (via=gz) ........................ PX4's own Gazebo MotorFailure plugin (rotor stops; PX4 not told)
  motor_off (via=px4), gps_*, imu_*, baro_*,
  mag_*, battery_fail ....................... PX4 MAV_CMD_INJECT_FAILURE (SYS_FAILURE_EN=1); sensor ones need
                                              our gz_bridge patch (patches/px4/0001-*) to have any effect in Gazebo
  gps_degrade, gps_noise .................... PX4 params SIM_GPS_USED (stock) and SIM_GPS_HSTD/VSTD/TAU (patch)
  rain, fog, light, camera_*, lidar_* ....... sensor_fx node (sensor-side processing stage)
  comms, comms_down, comms_up ............... comms_relay node
  battery, battery_drain .................... battery_model node (custom battery, labelled)
"""
import json
import math
import time

import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from std_msgs.msg import String
from px4_msgs.msg import VehicleCommand, VehicleCommandAck

from swarmsim_interfaces.srv import Inject
from .common import EVENTS_QOS, LATCHED, PX4_QOS, Gz, load_swarm, parse_kv, px4_param_set

UNIT = {'gyro': 0, 'accel': 1, 'mag': 2, 'baro': 3, 'gps': 4, 'battery': 100, 'motor': 101}
FTYPE = {'ok': 0, 'off': 1, 'stuck': 2, 'garbage': 3, 'wrong': 4}
ACK = {0: 'accepted', 1: 'temporarily rejected', 2: 'denied', 3: 'unsupported', 4: 'failed', 5: 'in progress'}

# Realistic standalone (no RTK, no SBAS) GNSS error, 1 sigma per axis; see SIM_VS_REALITY #12
GPS_REALISTIC = {'hstd': 1.0, 'vstd': 1.8, 'tau': 60.0}


def default_state(n):
    return {
        'wind': {'speed': 0.0, 'dir': 270.0, 'turb': 'none', 'gust_rate': 0.0, 'gust_amp': 0.0},
        'weather': {'rain': 0.0, 'fog_visibility_m': None, 'light': 1.0},
        'comms': {'range_m': 400.0, 'max_range_m': 800.0, 'loss': 0.01, 'latency_ms': 20.0,
                  'jitter_ms': 5.0, 'bw_kbps': 250.0, 'seed': 1},
        'drones': {f'drone_{k}': {'gps': 'ok', 'gps_model': 'stock', 'imu': 'ok', 'baro': 'ok', 'mag': 'ok',
                                  'motor_off': None, 'thrust': {}, 'camera': 'ok', 'lidar': 'ok',
                                  'comms': 'up', 'battery': {}} for k in range(1, n + 1)},
    }


class EnvManager(Node):
    def __init__(self):
        super().__init__('env_manager')
        self.sw = load_swarm(self.declare_parameter('swarm_json', '').value or None)
        self.n = len(self.sw['drones'])
        self.state = default_state(self.n)
        self.gz = Gz()
        self.cbg = ReentrantCallbackGroup()   # acks arrive while a service call waits
        self.pub_state = self.create_publisher(String, '/swarm/env_state', LATCHED)
        self.pub_event = self.create_publisher(String, '/swarm/events', EVENTS_QOS)
        self.cmd = {}
        self.acks = {}
        for d in self.sw['drones']:
            k = d['id']
            self.cmd[k] = self.create_publisher(VehicleCommand, f'/drone_{k}/fmu/in/vehicle_command', PX4_QOS)
            self.create_subscription(VehicleCommandAck, f'/drone_{k}/fmu/out/vehicle_command_ack_v1',
                                     lambda m, k=k: self.acks.__setitem__(k, (time.time(), m)), PX4_QOS,
                                     callback_group=self.cbg)
            self.gz.send_str(f'/model/drone_{k}/swarm/thrust', 'all=1')        # warm up publishers
            self.gz.send_int(f'/model/drone_{k}/motor_failure/motor_number', 0)
        self.gz.send_str('/swarm/wind', 'enable=1')
        self.create_service(Inject, '/swarm/inject', self.on_inject, callback_group=self.cbg)
        self.publish_state()
        # re-sent every 2 s: a late subscriber (the dashboard's bridge) may miss the latched sample,
        # and the demo's pre-flight checklist (and so take-off) waits for it
        self.create_timer(2.0, self.publish_state)
        self.get_logger().info(f'env_manager up for {self.n} drones: /swarm/inject')

    # ---------------------------------------------------------------- helpers
    def publish_state(self):
        try:
            data = json.dumps(self.state)
        except RuntimeError:                  # changed by an injection mid-dump: the next tick sends it
            return
        self.pub_state.publish(String(data=data))

    def event(self, target, action, args, ok, msg):
        e = {'t_sim': self.get_clock().now().nanoseconds * 1e-9, 't_wall': time.time(), 'target': target,
             'action': action, 'args': args, 'ok': ok, 'message': msg}
        self.pub_event.publish(String(data=json.dumps(e)))
        (self.get_logger().info if ok else self.get_logger().warn)(f'{target} {action} {args}: {msg}')

    def targets(self, target):
        if target in ('all', '', 'world', None):
            return [d['id'] for d in self.sw['drones']]
        if target.startswith('drone_') and target[6:].isdigit() and 1 <= int(target[6:]) <= self.n:
            return [int(target[6:])]
        raise ValueError(f'unknown target {target!r} (all, world, drone_1..drone_{self.n})')

    def px4_failure(self, k, unit, ftype, instance=0):
        m = VehicleCommand()
        m.timestamp = int(self.get_clock().now().nanoseconds / 1000)
        m.command = VehicleCommand.VEHICLE_CMD_INJECT_FAILURE
        m.param1, m.param2, m.param3 = float(UNIT[unit]), float(FTYPE[ftype]), float(instance)
        m.target_system, m.target_component = k, 1
        m.source_system, m.source_component = 1, 1
        m.from_external = True
        sent = time.time()
        for _ in range(3):                       # best-effort link: repeat; the manager dedups
            self.cmd[k].publish(m)
            time.sleep(0.05)
        return sent

    def ack_since(self, k, sent, wait_s=1.5):
        end = time.time() + wait_s
        while time.time() < end:
            a = self.acks.get(k)
            if a and a[0] >= sent and a[1].command == VehicleCommand.VEHICLE_CMD_INJECT_FAILURE:
                return ACK.get(a[1].result, str(a[1].result))
            time.sleep(0.05)
        return 'no ack'

    def param(self, k, name, value):
        ok, out = px4_param_set(k - 1, name, value)
        if not ok:
            raise RuntimeError(f'param {name} on drone_{k}: {out}')

    # ---------------------------------------------------------------- service
    def on_inject(self, req, res):
        try:
            res.message = self.apply(req.target, req.action.strip(), req.args)
            res.ok = True
        except Exception as e:  # noqa: BLE001 - every failure goes back to the caller
            res.ok, res.message = False, str(e)
        self.event(req.target, req.action, req.args, res.ok, res.message)
        self.publish_state()
        return res

    def apply(self, target, action, args):
        a = parse_kv(args)
        st = self.state
        # ---------------- world: weather and comms
        if action == 'wind':
            for key in ('speed', 'dir', 'gust_rate', 'gust_amp'):
                if key in a:
                    st['wind'][key] = float(a[key])
            if 'turb' in a:
                st['wind']['turb'] = a['turb']
            self.gz.send_str('/swarm/wind', args)
            return f'wind {st["wind"]}' + (f', gust {a["gust"]}' if 'gust' in a else '')
        if action == 'calm':
            st['wind'].update(speed=0.0, turb='none', gust_rate=0.0, gust_amp=0.0)
            self.gz.send_str('/swarm/wind', 'speed=0 turb=none gust_rate=0 gust_amp=0')
            return 'wind off'
        if action in ('rain', 'fog', 'light', 'clear'):
            w = st['weather']
            if action == 'rain':
                w['rain'] = min(1.0, max(0.0, float(a.get('intensity', 0.5))))
            elif action == 'fog':
                w['fog_visibility_m'] = float(a.get('visibility', 100))
            elif action == 'light':
                w['light'] = min(1.0, max(0.02, float(a.get('level', 0.2))))
            else:
                w.update(rain=0.0, fog_visibility_m=None, light=1.0)
            return f'weather {w} (sensor processing only: no effect on flight)'
        if action == 'comms':
            for key in ('range_m', 'max_range_m', 'loss', 'latency_ms', 'jitter_ms', 'bw_kbps', 'seed'):
                if key in a:
                    st['comms'][key] = float(a[key])
            return f'comms {st["comms"]}'

        out = []
        for k in self.targets(target):
            d = st['drones'][f'drone_{k}']
            # ---------------- GPS
            if action in ('gps_loss', 'gps_restore', 'gps_stuck', 'gps_jump'):
                if action == 'gps_jump':
                    self.param(k, 'SIM_GPS_JUMP', float(a.get('m', 50)))
                ftype = {'gps_loss': 'off', 'gps_restore': 'ok', 'gps_stuck': 'stuck', 'gps_jump': 'wrong'}[action]
                ack = self.ack_since(k, self.px4_failure(k, 'gps', ftype))
                d['gps'] = {'off': 'lost', 'ok': 'ok', 'stuck': 'stuck', 'wrong': f'jumped {a.get("m", 50)} m'}[ftype]
                out.append(f'drone_{k}: PX4 ack {ack}')
            elif action == 'gps_degrade':
                self.param(k, 'SIM_GPS_HSTD', float(a.get('hstd', 4.0)))
                self.param(k, 'SIM_GPS_VSTD', float(a.get('vstd', 8.0)))
                self.param(k, 'SIM_GPS_USED', int(a.get('sats', 6)))
                d['gps_model'] = f'degraded h{a.get("hstd", 4.0)} v{a.get("vstd", 8.0)} m, {a.get("sats", 6)} sats'
                out.append(f'drone_{k}: {d["gps_model"]}')
            elif action in ('gps_noise', 'gps_clean'):
                p = dict(GPS_REALISTIC) if action == 'gps_noise' else {'hstd': 0.0, 'vstd': 0.0, 'tau': 60.0}
                p.update({kk: float(a[kk]) for kk in ('hstd', 'vstd', 'tau') if kk in a})
                self.param(k, 'SIM_GPS_HSTD', p['hstd'])
                self.param(k, 'SIM_GPS_VSTD', p['vstd'])
                self.param(k, 'SIM_GPS_TAU', p['tau'])
                self.param(k, 'SIM_GPS_USED', int(a.get('sats', 10)))
                d['gps_model'] = 'stock' if p['hstd'] == 0 else f'realistic h{p["hstd"]} v{p["vstd"]} m tau {p["tau"]} s'
                out.append(f'drone_{k}: GNSS model {d["gps_model"]}')
            # ---------------- other PX4 sensors
            elif action in ('imu_loss', 'imu_stuck', 'imu_restore'):
                ftype = {'imu_loss': 'off', 'imu_stuck': 'stuck', 'imu_restore': 'ok'}[action]
                acks = [self.ack_since(k, self.px4_failure(k, u, ftype)) for u in ('gyro', 'accel')]
                d['imu'] = {'off': 'lost', 'stuck': 'stuck', 'ok': 'ok'}[ftype]
                out.append(f'drone_{k}: PX4 ack gyro {acks[0]}, accel {acks[1]}')
            elif action in ('baro_loss', 'baro_restore', 'mag_loss', 'mag_restore'):
                unit, what = action.split('_')
                ftype = 'off' if what == 'loss' else 'ok'
                ack = self.ack_since(k, self.px4_failure(k, unit, ftype))
                d[unit] = 'lost' if ftype == 'off' else 'ok'
                out.append(f'drone_{k}: PX4 ack {ack}')
            elif action == 'param':         # raw access: name=SIM_GPS_USED value=3
                self.param(k, a['name'], a['value'])
                out.append(f'drone_{k}: {a["name"]} = {a["value"]}')
            elif action == 'px4_failure':   # raw access: unit=gps type=stuck instance=0
                ack = self.ack_since(k, self.px4_failure(k, a['unit'], a.get('type', 'off'), int(a.get('instance', 0))))
                out.append(f'drone_{k}: PX4 ack {ack}')
            # ---------------- motors
            elif action == 'motor_off':
                m = int(a.get('motor', 1))
                if a.get('via', 'gz') == 'px4':
                    ack = self.ack_since(k, self.px4_failure(k, 'motor', 'off', m))
                    out.append(f'drone_{k}: motor {m} stopped by PX4 (it knows), ack {ack}')
                else:
                    self.gz.send_int(f'/model/drone_{k}/motor_failure/motor_number', m)
                    out.append(f'drone_{k}: motor {m} stopped in Gazebo (PX4 not told)')
                d['motor_off'] = m
            elif action == 'motor_restore':
                self.gz.send_int(f'/model/drone_{k}/motor_failure/motor_number', 0)
                self.ack_since(k, self.px4_failure(k, 'motor', 'ok', 0), 0.3)
                d['motor_off'] = None
                out.append(f'drone_{k}: motors restored')
            elif action in ('thrust', 'thrust_restore'):
                if action == 'thrust':
                    m, s = int(a.get('motor', 1)), float(a.get('scale', 0.7))
                    self.gz.send_str(f'/model/drone_{k}/swarm/thrust', f'{m - 1}={s}')
                    d['thrust'][str(m)] = s
                else:
                    self.gz.send_str(f'/model/drone_{k}/swarm/thrust', 'all=1')
                    d['thrust'] = {}
                out.append(f'drone_{k}: thrust {d["thrust"] or "normal"}')
            # ---------------- payload sensors (sensor_fx)
            elif action in ('camera_drop', 'camera_restore', 'lidar_drop', 'lidar_restore'):
                sensor, what = action.split('_')
                rate = 0.0 if what == 'restore' else min(1.0, max(0.0, float(a.get('rate', 1.0))))
                d[sensor + '_drop_rate'] = rate
                d[sensor] = 'ok' if rate == 0 else ('dropped' if rate >= 1.0 else f'dropping {rate:.0%} of frames')
                out.append(f'drone_{k}: {sensor} {d[sensor]}')
            # ---------------- battery
            elif action in ('battery', 'battery_drain', 'battery_reset'):
                b = d['battery']
                if action == 'battery':
                    b['set_soc'] = float(a.get('soc', 0.3))
                    b['nonce'] = time.time()
                elif action == 'battery_drain':
                    b['drain_x'] = float(a.get('x', 3.0))
                else:
                    d['battery'] = {'reset': time.time()}
                out.append(f'drone_{k}: battery {d["battery"]}')
            elif action == 'battery_fail':
                ack = self.ack_since(k, self.px4_failure(k, 'battery', 'off'))
                out.append(f'drone_{k}: PX4 battery reports empty, ack {ack}')
            # ---------------- comms per drone
            elif action in ('comms_down', 'comms_up'):
                d['comms'] = 'down' if action == 'comms_down' else 'up'
                out.append(f'drone_{k}: radio {d["comms"]}')
            elif action == 'status':
                out.append(json.dumps(d))
            else:
                raise ValueError(f'unknown action {action!r}')
        return '; '.join(out)


def main():
    rclpy.init()
    node = EnvManager()
    from rclpy.executors import MultiThreadedExecutor
    ex = MultiThreadedExecutor(num_threads=4)   # service calls wait for PX4 acks
    ex.add_node(node)
    try:
        ex.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
