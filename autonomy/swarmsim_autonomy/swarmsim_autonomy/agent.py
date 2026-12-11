"""Reference on-board autonomy: one per drone, in the drone's namespace (/drone_k).

Talks only to its own drone (PX4 through /drone_k/fmu/in|out, its own battery) and to the other
drones through /drone_k/radio/tx|rx. Missions (autonomy/missions/*.yaml):
  survey     lawnmower lanes split among the drones (plan.py), photos and LiDAR by the mapper
             node; lanes of a lost drone are re-allocated by the lowest-id live drone.
  formation  the lowest-id live drone leads along waypoints, the others hold offsets from it.
Collision avoidance (both): every drone knows the others' positions from their radio heartbeats;
inside `avoid_m` it adds a velocity away from each neighbour, and the higher id of a pair inside
`separation_m` yields (stops its own progress). Transit heights are layered by id.

Radio heartbeat (2 Hz, JSON, ~200 B): {"k":id,"t":sim,"p":[e,n,u],"v":[ve,vn],"st":state,
 "done":[lane ids],"q":[queued lane ids],"cur":[lane, fraction],"alloc":{lane:drone},"gen":n,
 "bat":soc}. Peers older than `lost_s` are lost.
Downlink to the ground station: /drone_k/autonomy/status (std_msgs/String JSON, 2 Hz).
Uplink from the ground station: /drone_k/autonomy/command (std_msgs/String JSON):
  {"cmd": "start", "mission": {...}, "drones": [ids]}  a drone waiting in `standby` (mission file
      with `standby: true`) loads the mission and flies it with the listed drones;
  {"cmd": "pause"} hold position; {"cmd": "resume"}; {"cmd": "abort"} drop the work, go home, land.
"""
import json
import math
import sys

import rclpy
from rclpy.executors import ExternalShutdownException
import yaml
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from px4_msgs.msg import (OffboardControlMode, TrajectorySetpoint, VehicleAttitude, VehicleCommand,
                          VehicleLandDetected, VehicleLocalPosition, VehicleStatus)
from sensor_msgs.msg import BatteryState
from std_msgs.msg import String
from swarmsim_interfaces.msg import RadioPacket

from .geo import Enu, quat_ned_frd_to_euler
from .plan import Survey, reallocate

PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
RADIO_QOS = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, history=HistoryPolicy.KEEP_LAST, depth=500)
NAN = float('nan')
NAV_OFFBOARD = 14
FAILED_NEAR_M = 150.0     # a failed neighbour this close to its landing spot may be on PX4's return
FAILED_WAIT_S = 120.0     # longest wait for it (a drone PX4 holds in place would otherwise block landing)
OUT = ('failed', 'rtl', 'landing', 'landed')     # states that take no more work ('return' = finished, can)


class Agent(Node):
    def __init__(self):
        super().__init__('agent')
        self.me = int(self.get_namespace().strip('/').split('_')[-1])
        path = self.declare_parameter('mission', '').value
        self.n = int(self.declare_parameter('drones', 1).value)
        self.team = list(range(1, self.n + 1))     # drones flying this mission
        self.load_mission(yaml.safe_load(open(path)))
        # --- state
        self.st = 'standby' if self.m.get('standby') else 'boot'
        self.why = None
        self.paused_from = None   # state to go back to after a pause
        self.aborted = False
        self.t_state = 0.0
        self.lp = None          # vehicle_local_position
        self.status = None
        self.att = None
        self.landed = None
        self.soc = None
        self.off = None         # mission ENU of this drone's PX4 local origin
        self.home = None        # mission ENU at take-off
        self.hold = None        # (state start, x, y): where a returning drone changes height
        self.waiting_for, self.wait_since = [], None    # landing turn: neighbours this drone waits on
        self.in_slot = False    # formation: reached the own slot (then flies at the formation height)
        self.peers = {}         # id -> last heartbeat (+ 'rx' sim time)
        self.queue = []         # [Lane] still to fly (first = current)
        self.cur_s = 0.0        # progress fraction on queue[0]
        self.done = set()
        self.alloc = {}         # lane id -> drone id (re-allocations, leader's)
        self.gen = 0
        self.handled_lost = set()
        self.seq = 0
        self.wp_i = 0
        self.events = []
        self.min_sep = {}       # radio-based closest approach per peer (truth is measured offline)
        # --- io (own drone only)
        q = PX4_QOS
        self.create_subscription(VehicleLocalPosition, 'fmu/out/vehicle_local_position_v1', self.on_lp, q)
        self.create_subscription(VehicleStatus, 'fmu/out/vehicle_status_v4', lambda m: setattr(self, 'status', m), q)
        self.create_subscription(VehicleAttitude, 'fmu/out/vehicle_attitude', lambda m: setattr(self, 'att', m), q)
        self.create_subscription(VehicleLandDetected, 'fmu/out/vehicle_land_detected', lambda m: setattr(self, 'landed', m), q)
        self.create_subscription(BatteryState, 'sim/battery', lambda m: setattr(self, 'soc', m.percentage), 10)
        self.create_subscription(RadioPacket, 'radio/rx', self.on_rx, RADIO_QOS)
        self.create_subscription(String, 'autonomy/command', self.on_command, 10)
        self.pub_mode = self.create_publisher(OffboardControlMode, 'fmu/in/offboard_control_mode', q)
        self.pub_sp = self.create_publisher(TrajectorySetpoint, 'fmu/in/trajectory_setpoint', q)
        self.pub_cmd = self.create_publisher(VehicleCommand, 'fmu/in/vehicle_command', q)
        self.pub_tx = self.create_publisher(RadioPacket, 'radio/tx', RADIO_QOS)
        self.pub_status = self.create_publisher(String, 'autonomy/status', 10)
        self.create_timer(0.1, self.tick)
        self.create_timer(0.5, self.heartbeat)
        self.start_at = float(self.declare_parameter('start_s', 5.0).value)
        self.log(f'agent up: {self.kind} mission "{self.m.get("name", "")}", {self.n} drones')

    def load_mission(self, m):
        self.m = m
        cam = m.get('camera', {})
        ref = m['reference']
        self.enu = Enu(ref['lat'], ref['lon'], ref['alt'])
        self.kind = m.get('type', 'survey')
        self.speed = float(m.get('speed_ms', 5.0))
        self.alt = float(m['altitude_m'])
        self.sep = float(m.get('separation_m', 8.0))
        self.avoid = float(m.get('avoid_m', 2.5 * self.sep))
        self.lost_s = float(m.get('lost_s', 6.0))
        self.rtl_soc = float(m.get('rtl_soc', 0.25))
        self.transit_alt = self.alt + float(m.get('transit_step_m', 3.0)) * (self.me - 1)
        self.lanes = {}
        if self.kind == 'survey':
            a = m['area']
            self.survey = Survey(tuple(a['center']), tuple(a['size']), a.get('heading_deg', 0.0), self.alt,
                                 cam.get('hfov_rad', 1.5708), cam.get('width_px', 640), cam.get('height_px', 360),
                                 a.get('overlap', 0.75), a.get('sidelap', 0.6), a.get('run_in_m', 10.0))
            self.lanes = {l.id: l for l in self.survey.lanes}

    def on_command(self, msg):
        """uplink from the ground station (dashboard mission panel)"""
        try:
            c = json.loads(msg.data)
        except ValueError:
            return
        cmd = c.get('cmd')
        if cmd == 'start' and self.st == 'standby':
            team = [int(k) for k in c.get('drones', [])]
            if self.me not in team:
                return self.log('mission started without me', drones=team)
            self.team, self.n = sorted(team), len(team)
            self.load_mission(c['mission'])
            self.peers = {k: v for k, v in self.peers.items() if k in self.team}
            self.log(f'mission received: {self.kind}', drones=self.team)
            self.set_state('boot')
        elif cmd == 'pause' and self.st in ('transit', 'survey', 'formation', 'return'):
            self.paused_from = self.st
            self.hold = (self.now(), self.lp.x, self.lp.y, self.lp.z)
            self.set_state('paused')
        elif cmd == 'resume' and self.st == 'paused':
            self.set_state(self.paused_from or 'return', why='resumed')
        elif cmd == 'abort' and self.st not in ('standby', 'landing', 'landed', 'failed'):
            self.aborted = True
            self.queue = []
            if self.st in ('boot', 'arming'):
                return self.set_state('standby', why='aborted before take-off')
            self.set_state('return', why='aborted')

    # ------------------------------------------------------------------ helpers
    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def log(self, text, **kw):
        rec = dict(t=round(self.now(), 2), k=self.me, ev=text, **kw)
        self.events.append(rec)
        print('AGENT ' + json.dumps(rec), flush=True)

    def set_state(self, s, **kw):
        if s != self.st:
            self.log(f'state {self.st} -> {s}', **kw)
            self.st, self.t_state = s, self.now()
            self.why = kw.get('why')                      # sent on autonomy/status (the GCS words it)

    def on_lp(self, m):
        self.lp = m
        if self.off is None and m.xy_global and m.ref_timestamp > 0:
            self.off = self.enu.from_geodetic(m.ref_lat, m.ref_lon, m.ref_alt)

    def climb_ceiling(self, t):
        # staggered take-off: drones launched closer than the separation take off one after another,
        # highest transit layer (highest id) first, each staying `sep` below such a neighbour until
        # that neighbour has finished its climb (the launch grid, 4 m, is tighter than the separation)
        ceiling = self.transit_alt
        for k, hb in self.peers.items():
            if k > self.me and hb.get('home') and hb.get('st') in ('arming', 'climb') and 'p' in hb \
                    and math.dist(hb['home'], self.home[:2]) < self.sep + 0.5 and t - hb['rx'] < 3:
                ceiling = min(ceiling, hb['p'][2] - self.sep)
        if len([k for k in self.peers if k > self.me]) < len([k for k in self.team if k > self.me]) \
                and t - self.t_state < 30:
            ceiling = -1e9                   # not heard every higher id yet: wait (max 30 s)
        return ceiling

    def pos(self):
        """own position in mission ENU (horizontal) and height above take-off"""
        return (self.off[0] + self.lp.y, self.off[1] + self.lp.x, -self.lp.z)

    def to_local(self, e, n):
        return n - self.off[1], e - self.off[0]          # NED x, y

    def cmd(self, command, p1=0.0, p2=0.0, p7=0.0):
        m = VehicleCommand()
        m.command, m.param1, m.param2, m.param7 = command, float(p1), float(p2), float(p7)
        m.target_system, m.target_component, m.source_system, m.source_component = self.me + 0, 1, 1, 1
        m.from_external = True
        m.timestamp = int(self.now() * 1e6)
        self.pub_cmd.publish(m)

    def send_sp(self, vel=None, z=None, yaw=NAN, pos=None):
        om = OffboardControlMode()
        om.timestamp = int(self.now() * 1e6)
        om.position = True
        om.velocity = vel is not None
        self.pub_mode.publish(om)
        sp = TrajectorySetpoint()
        sp.timestamp = om.timestamp
        if pos is not None:
            sp.position = [float(pos[0]), float(pos[1]), float(pos[2])]
            sp.velocity = [NAN, NAN, NAN]
        else:
            sp.position = [NAN, NAN, float(z)]
            sp.velocity = [float(vel[0]), float(vel[1]), NAN]
        sp.yaw = float(yaw)
        self.pub_sp.publish(sp)

    # ------------------------------------------------------------------ radio
    def on_rx(self, m):
        try:
            hb = json.loads(bytes(m.payload).decode())
        except (ValueError, UnicodeDecodeError):
            return                                   # not a heartbeat (e.g. another node's packet)
        if not isinstance(hb, dict) or hb.get('k') in (None, self.me) or hb['k'] not in self.team:
            return
        hb['rx'] = self.now()
        self.peers[hb['k']] = hb
        self.done |= set(hb.get('done', []))
        if hb.get('gen', 0) > self.gen and hb['k'] == self.leader():
            self.adopt(hb['alloc'], hb['gen'])

    def heartbeat(self):
        if self.lp is None or self.off is None:
            return
        p = self.pos()
        hb = {'k': self.me, 't': round(self.now(), 2), 'p': [round(v, 2) for v in p],
              'v': [round(self.lp.vy, 2), round(self.lp.vx, 2)], 'st': self.st,
              'done': sorted(self.done), 'q': [l.id for l in self.queue],
              'cur': [self.queue[0].id, round(self.cur_s, 3)] if self.queue else None,
              'alloc': {str(k): v for k, v in self.alloc.items()}, 'gen': self.gen,
              'bat': None if self.soc is None else round(self.soc, 3),
              'home': None if self.home is None else [round(v, 1) for v in self.home[:2]]}
        data = json.dumps(hb, separators=(',', ':')).encode()
        self.seq += 1
        pk = RadioPacket(src=f'drone_{self.me}', dst='all', seq=self.seq, payload=list(data))
        pk.stamp = self.get_clock().now().to_msg()
        self.pub_tx.publish(pk)
        st = dict(hb, peers={k: round(self.now() - v['rx'], 1) for k, v in self.peers.items()},
                  leader=self.leader(), lanes_total=len(getattr(self, 'lanes', {})), why=getattr(self, 'why', None))
        self.pub_status.publish(String(data=json.dumps(st)))

    def alive(self):
        """ids that can still work: me (unless done/failed) and peers heard recently and not out"""
        t = self.now()
        out = {k for k, h in self.peers.items()
               if t - h['rx'] < self.lost_s and h.get('st') not in OUT}
        if self.st not in OUT:
            out.add(self.me)
        return out

    def leader(self):
        a = self.alive()
        return min(a) if a else self.me

    def adopt(self, alloc, gen):
        """leader's allocation: take the lanes given to me that I don't have and nobody finished"""
        self.gen = gen
        self.alloc = {int(k): int(v) for k, v in alloc.items()}
        have = {l.id for l in self.queue}
        for lid, k in sorted(self.alloc.items()):
            if k == self.me and lid not in have and lid not in self.done:
                self.queue.append(self.lanes[lid])
                self.log('lane allocated to me', lane=lid, gen=gen)
        # lanes given to someone else are theirs
        if self.queue:
            keep = [self.queue[0]] + [l for l in self.queue[1:] if self.alloc.get(l.id, self.me) == self.me]
            self.queue = keep

    def check_lost(self):
        """leader only: hand out the work of drones that stopped"""
        if self.kind != 'survey' or self.leader() != self.me or self.st not in ('transit', 'survey', 'return'):
            return
        t = self.now()
        for k, h in list(self.peers.items()):
            gone = t - h['rx'] >= self.lost_s or h.get('st') in OUT
            if not gone or k in self.handled_lost:
                continue
            self.handled_lost.add(k)
            orphans = []
            live = self.alive()
            for lid in h.get('q', []):
                if lid in self.done or (self.alloc.get(lid, k) != k and self.alloc[lid] in live):
                    continue                          # finished, or already handed to a live drone
                orphans.append(self.lanes[lid])          # a lane cut short is flown again in full
            if not orphans:
                self.log('drone lost, nothing left to cover', lost=k)
                continue
            work = {}
            for j in self.alive():
                if j == self.me:
                    work[j] = {'pos': self.pos()[:2], 'queue': list(self.queue)}
                else:
                    ph = self.peers[j]
                    work[j] = {'pos': tuple(ph['p'][:2]), 'queue': [self.lanes[x] for x in ph.get('q', []) if x not in self.done]}
            got = reallocate(orphans, work, self.speed)
            self.gen += 1
            self.alloc.update(got)
            self.log('drone lost: lanes re-allocated', lost=k, why=h.get('st') if t - h['rx'] < self.lost_s else 'silent',
                     alloc=got, gen=self.gen)
            self.adopt({str(a): b for a, b in self.alloc.items()}, self.gen)

    # ------------------------------------------------------------------ guidance
    def avoidance(self, p):
        """velocity (ve, vn) pushing away from neighbours, and whether to yield"""
        ve = vn = 0.0
        yield_ = False
        t = self.now()
        for k, h in self.peers.items():
            age = t - h['rx']
            if age > 2.0 or h.get('st') in ('landed',):
                continue
            q = (h['p'][0] + h['v'][0] * age, h['p'][1] + h['v'][1] * age, h['p'][2])
            d3 = math.dist(p, q)
            self.min_sep[k] = min(self.min_sep.get(k, 1e9), d3)
            dh = math.hypot(p[0] - q[0], p[1] - q[1])
            if d3 < self.avoid and dh > 1e-3 and abs(p[2] - q[2]) < self.sep:
                w = (self.avoid - d3) / (self.avoid - self.sep * 0.5)
                ve += (p[0] - q[0]) / dh * w * self.speed
                vn += (p[1] - q[1]) / dh * w * self.speed
                if d3 < self.sep and self.me > k:
                    yield_ = True
        return ve, vn, yield_

    def fly_to(self, target, z, yaw=NAN, speed=None, final=True):
        """velocity toward target (e, n) with braking, plus avoidance; returns distance"""
        p = self.pos()
        dx, dy = target[0] - p[0], target[1] - p[1]
        d = math.hypot(dx, dy)
        v = min(speed or self.speed, 0.6 * d if final else speed or self.speed)
        ve, vn = (dx / d * v, dy / d * v) if d > 0.05 else (0.0, 0.0)
        ae, an, yld = self.avoidance(p)
        if yld:
            ve, vn = 0.0, 0.0
        ve, vn = ve + ae, vn + an
        s = math.hypot(ve, vn)
        if s > self.speed * 1.2:
            ve, vn = ve / s * self.speed * 1.2, vn / s * self.speed * 1.2
        self.send_sp(vel=(vn, ve), z=-z, yaw=yaw)          # NED: vx north, vy east
        return d

    def follow_lane(self):
        lane = self.queue[0]
        p = self.pos()
        ux, uy = (lane.b[0] - lane.a[0]) / lane.length, (lane.b[1] - lane.a[1]) / lane.length
        s = ((p[0] - lane.a[0]) * ux + (p[1] - lane.a[1]) * uy) / lane.length
        self.cur_s = max(self.cur_s, min(1.0, s))
        carrot = lane.point(min(1.0, max(0.0, s) + 8.0 / lane.length))
        yaw = math.atan2(ux, uy)                              # NED heading of the lane
        d = self.fly_to(carrot, self.alt, yaw=yaw, final=s > 0.95)
        return s >= 0.999 or (s > 0.95 and d < 1.0)

    # ------------------------------------------------------------------ main loop
    def tick(self):
        t = self.now()
        if self.lp is None or self.status is None or self.off is None or t < self.start_at:
            return
        st = self.st
        nav, armed = self.status.nav_state, self.status.arming_state == 2
        p = self.pos()
        # own health: PX4 took over, flipped, battery
        if st in ('transit', 'survey', 'formation', 'return', 'rtl', 'paused'):
            if self.att is not None:
                r, pt, _ = quat_ned_frd_to_euler(self.att.q)
                if math.degrees(math.acos(max(-1, min(1, math.cos(r) * math.cos(pt))))) > 60:
                    return self.set_state('failed', why='attitude lost (tilt > 60 deg)')
            if nav != NAV_OFFBOARD:
                return self.set_state('failed', why=f'PX4 left offboard (nav_state {nav})')
            if self.soc is not None and self.soc < self.rtl_soc and st != 'rtl':
                self.log('battery low: returning', soc=round(self.soc, 3))
                self.set_state('rtl', why='battery')
                return
        if st == 'standby':
            return                                    # on the ground, waiting for a mission
        if st == 'paused':
            return self.send_sp(pos=self.hold[1:4])
        if st == 'boot':
            self.home = (round(p[0], 1), round(p[1], 1), p[2])
            self.set_state('arming')
        elif st == 'arming':
            self.send_sp(pos=(self.lp.x, self.lp.y, self.lp.z))
            if t - self.t_state > 1.0 and (t - self.t_state) % 1.0 < 0.11:
                if nav != NAV_OFFBOARD:
                    self.cmd(VehicleCommand.VEHICLE_CMD_DO_SET_MODE, 1, 6)
                elif not armed and self.climb_ceiling(t) > self.home[2] + 1.5:
                    self.cmd(VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM, 1)   # (staggered take-off)
            if armed and nav == NAV_OFFBOARD:
                self.set_state('climb')
        elif st == 'climb':
            x, y = self.to_local(*self.home[:2])
            ceiling = self.climb_ceiling(t)
            self.send_sp(pos=(x, y, -max(ceiling, self.home[2] + 1.5)))
            if p[2] > self.transit_alt - 0.7:
                if self.kind == 'survey':
                    # every drone must compute the same partition: use the take-off points the
                    # drones broadcast (fixed), not their current positions (moving)
                    starts = {k: tuple(self.peers[k]['home']) for k in self.peers if self.peers[k].get('home')}
                    starts[self.me] = self.home[:2]
                    if len(starts) < self.n and t - self.t_state < 20:
                        return                       # wait (up to 20 s) to hear everyone, then plan
                    plan = self.survey.partition(starts)
                    self.queue = [self.lanes[i] for i in plan.get(self.me, [])]
                    self.log('plan', lanes=plan.get(self.me, []), partition=plan, drones=sorted(starts))
                    self.set_state('transit')
                else:
                    self.set_state('formation')
        elif st == 'transit':
            self.check_lost()
            self.queue = [l for l in self.queue if l.id not in self.done]
            if not self.queue:
                return self.set_state('return')
            lane = self.queue[0]
            # go to the lane start at transit height, descend to survey height there
            d = self.fly_to(lane.a, self.transit_alt if math.dist(p[:2], lane.a) > 15 else self.alt,
                            yaw=math.atan2(lane.b[0] - lane.a[0], lane.b[1] - lane.a[1]))
            if d < 2.0 and abs(p[2] - self.alt) < 1.0:
                self.cur_s = 0.0
                self.set_state('survey', lane=lane.id)
        elif st == 'survey':
            self.check_lost()
            if self.follow_lane():
                lid = self.queue.pop(0).id
                self.done.add(lid)
                self.cur_s = 0.0
                self.log('lane done', lane=lid, left=[l.id for l in self.queue])
                self.set_state('transit')
        elif st == 'formation':
            self.formation_step(p)
        elif st in ('return', 'rtl'):
            if st == 'return' and not self.aborted:
                self.check_lost()
                if self.queue:
                    return self.set_state('transit', why='new lanes')
            if abs(p[2] - self.transit_alt) > 1.0 and math.dist(p[:2], self.home[:2]) > 3.0:
                # change height in place first (slots and lanes are far apart), then fly home on the
                # own layer: everyone turning home together would otherwise climb through each other
                if self.hold is None or self.hold[0] != self.t_state or len(self.hold) != 3:
                    self.hold = (self.t_state, self.lp.x, self.lp.y)
                return self.send_sp(pos=(self.hold[1], self.hold[2], -self.transit_alt))
            d = self.fly_to(self.home[:2], self.transit_alt)
            # one landing at a time among drones whose landing spots are closer than the separation,
            # lowest first: wait on the own layer while such a neighbour is descending, or is waiting
            # over its own spot below this drone (descending past it would break the separation)
            busy = [k for k, hb in self.peers.items()
                    if hb.get('home') and math.dist(hb['home'], self.home[:2]) < self.sep + 0.5
                    and t - hb['rx'] < 3 and 'p' in hb and hb['p'][2] > self.home[2] + 1.5
                    and (hb.get('st') == 'landing'
                         or (hb.get('st') in ('return', 'rtl') and hb['p'][2] < p[2] - 0.5
                             and math.dist(hb['p'][:2], hb['home']) < 3.0)
                         # a neighbour that PX4 flies itself (failsafe return) does not take turns and
                         # cannot be told to: let it come home and land first, at most FAILED_WAIT_S
                         or (hb.get('st') == 'failed' and math.dist(hb['p'][:2], hb['home']) < FAILED_NEAR_M))]
            if d < 1.5 and busy:
                if self.wait_since is None:
                    self.wait_since = t
                if all(self.peers[k].get('st') == 'failed' for k in busy) and t - self.wait_since > FAILED_WAIT_S:
                    busy = []                         # do not wait forever on a drone PX4 holds in place
            if busy and busy != self.waiting_for:
                self.log('waiting to land', peers=busy)
            self.waiting_for = busy
            if d < 1.5 and not busy:
                self.cmd(VehicleCommand.VEHICLE_CMD_NAV_LAND)
                self.set_state('landing')
        elif st == 'landing':
            if self.landed is not None and self.landed.landed:
                self.set_state('landed', min_sep_radio={k: round(v, 1) for k, v in self.min_sep.items()})
        elif st == 'failed':
            pass                                      # PX4's own failsafe has the vehicle

    def formation_step(self, p):
        f = self.m['formation']
        lead = self.leader()
        wps = f['waypoints']
        if lead == self.me:
            if self.wp_i >= len(wps) or self.aborted:
                return self.set_state('return')
            d = self.fly_to(tuple(wps[self.wp_i]), self.alt, speed=f.get('speed_ms', 3.0))
            if d < 2.0:
                self.wp_i += 1
                self.log('waypoint reached', wp=self.wp_i)
            return
        h = self.peers.get(lead)
        if not h:
            return self.send_sp(vel=(0.0, 0.0), z=-self.alt)
        if h.get('st') == 'return':
            return self.set_state('return')
        slot = sorted(self.alive()).index(self.me)
        off = f['offsets'][min(slot - 1, len(f['offsets']) - 1)] if slot > 0 else [0, 0]
        ve, vn = h['v']
        hd = math.atan2(ve, vn) if math.hypot(ve, vn) > 0.3 else 0.0     # leader's course (from north)
        # offset given as [right, back] of the leader, rotated by its course
        r, b = off
        oe = r * math.cos(hd) - b * math.sin(hd)
        on = -r * math.sin(hd) - b * math.cos(hd)
        age = self.now() - h['rx']
        target = (h['p'][0] + ve * age + oe, h['p'][1] + vn * age + on)
        # form up on the own transit layer (layers are `sep` apart), drop to the formation height only
        # once over the own slot: paths to the slots cross above the launch grid
        if not self.in_slot and math.dist(self.pos()[:2], target) < 3.0:
            self.in_slot = True
            self.log('in formation slot', slot=slot)
        self.fly_to(target, self.alt if self.in_slot else self.transit_alt, speed=f.get('speed_ms', 3.0) * 1.6)


def main():
    rclpy.init(args=sys.argv)
    n = Agent()
    try:
        rclpy.spin(n)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        n.destroy_node()
        rclpy.try_shutdown()
