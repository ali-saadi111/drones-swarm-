"""WGS84 <-> local tangent-plane (ENU) conversions and the PX4 frame conventions, in one place.

Frames used by the reference autonomy (docs/INTERFACE.md "Frames"):
  mission ENU  x east, y north, z up, metres from the mission reference (lat0, lon0, alt0).
               Shared by every drone; the only frame that crosses the radio.
  PX4 local    NED (x north, y east, z down), origin = that drone's EKF origin (ref_lat/ref_lon/
               ref_alt in vehicle_local_position), so it differs per drone.
  PX4 body     FRD (x forward, y right, z down); ROS body FLU (x forward, y left, z up).
ENU <-> NED: (e, n, u) <-> (n, e, -d).  FLU <-> FRD: (x, y, z) <-> (x, -y, -z).
Yaw: PX4 heading is from north, clockwise (NED); ENU yaw is from east, counter-clockwise:
  yaw_enu = pi/2 - yaw_ned.
"""
import math

A = 6378137.0
F = 1 / 298.257223563
E2 = F * (2 - F)


def geodetic_to_ecef(lat, lon, h):
    la, lo = math.radians(lat), math.radians(lon)
    n = A / math.sqrt(1 - E2 * math.sin(la) ** 2)
    return ((n + h) * math.cos(la) * math.cos(lo), (n + h) * math.cos(la) * math.sin(lo),
            (n * (1 - E2) + h) * math.sin(la))


def ecef_to_geodetic(x, y, z):
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - E2))
    for _ in range(5):
        n = A / math.sqrt(1 - E2 * math.sin(lat) ** 2)
        h = p / math.cos(lat) - n
        lat = math.atan2(z, p * (1 - E2 * n / (n + h)))
    n = A / math.sqrt(1 - E2 * math.sin(lat) ** 2)
    return math.degrees(lat), math.degrees(lon), p / math.cos(lat) - n


class Enu:
    """Exact ENU tangent plane at (lat0, lon0, alt0)."""

    def __init__(self, lat0, lon0, alt0=0.0):
        self.lat0, self.lon0, self.alt0 = lat0, lon0, alt0
        self.o = geodetic_to_ecef(lat0, lon0, alt0)
        la, lo = math.radians(lat0), math.radians(lon0)
        self.r = ((-math.sin(lo), math.cos(lo), 0.0),
                  (-math.sin(la) * math.cos(lo), -math.sin(la) * math.sin(lo), math.cos(la)),
                  (math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)))

    def from_geodetic(self, lat, lon, alt):
        x, y, z = geodetic_to_ecef(lat, lon, alt)
        d = (x - self.o[0], y - self.o[1], z - self.o[2])
        return tuple(sum(self.r[i][j] * d[j] for j in range(3)) for i in range(3))

    def to_geodetic(self, e, n, u):
        d = [self.r[0][j] * e + self.r[1][j] * n + self.r[2][j] * u for j in range(3)]
        return ecef_to_geodetic(self.o[0] + d[0], self.o[1] + d[1], self.o[2] + d[2])


def quat_ned_frd_to_euler(q):
    """PX4 vehicle_attitude q (w, x, y, z; FRD body -> NED) -> roll, pitch, yaw (rad, NED)."""
    w, x, y, z = q
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return roll, pitch, yaw


def quat_ned_frd_to_enu_flu(q):
    """Rotate a PX4 attitude (FRD body in NED) into ROS convention (FLU body in ENU): q_enu_flu =
    q(NED->ENU) * q_ned_frd * q(FLU->FRD). Returns (x, y, z, w) as geometry_msgs wants."""
    # NED->ENU is a rotation of pi about (1, 1, 0)/sqrt2; FLU->FRD is pi about x.
    return _q_conv(*q)


def _qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw)


_S = 0.5 ** 0.5
Q_NED_TO_ENU = (0.0, _S, _S, 0.0)      # rotation pi about (x+y)/sqrt2
Q_FLU_TO_FRD = (0.0, 1.0, 0.0, 0.0)    # rotation pi about x


def _q_conv(w, x, y, z):
    qw, qx, qy, qz = _qmul(_qmul(Q_NED_TO_ENU, (w, x, y, z)), Q_FLU_TO_FRD)
    return qx, qy, qz, qw


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi
