// swarmsim: per-drone environment effects for Gazebo Harmonic (gz-sim 8). Model system plugin.
//
// 1. Wind on the airframe. Air velocity = steady wind (log profile with height) + discrete
//    1-cosine gusts + Dryden turbulence (MIL-F-8785C low-altitude model, see DECISIONS D-028).
//    Forces from the air velocity relative to the drone:
//      - body drag      F = -1/2 rho CdA |v_rel| v_rel      (CdA horizontal / vertical, on base_link)
//      - rotor drag     the x500's MulticopterMotorModel already applies -c*w*v_body (in-plane);
//                       we add +c*w*v_wind (in-plane) per rotor so the total is -c*w*(v_body-v_wind).
//    No aerodynamic moments other than those from forces applied at the rotors.
// 2. Reduced thrust per motor. Counter-force (1-k) * kf * w^2 along the rotor axis at each rotor,
//    plus the matching share of its drag moment, so motor m delivers k times its modelled thrust.
//
// Control (gz-transport):
//   /swarm/wind                    gz.msgs.StringMsg "speed=6 dir=270 turb=moderate gust=4,90,3 seed=7"
//                                  keys: speed [m/s at 6.1 m], dir [deg, FROM, 0 = north, 90 = east],
//                                  turb = none|light|moderate|severe|<sigma_w m/s>,
//                                  gust = amplitude,dir_deg,duration_s (one 1-cosine gust, now),
//                                  gust_rate = random gusts per minute, gust_amp = their max amplitude,
//                                  enable = 0|1. Unspecified keys keep their value.
//   /model/<name>/swarm/thrust     gz.msgs.StringMsg "1=0.6" (motor index 0-based = k; "all=1" resets)
//   /model/<name>/swarm/air        gz.msgs.Float_V out, 25 Hz:
//                                  [sim_t, wind_e, wind_n, wind_u, drag_e, drag_n, drag_u, height_m,
//                                   turb_u, turb_v, turb_w, gust_speed]

#include <gz/plugin/Register.hh>
#include <gz/sim/System.hh>
#include <gz/sim/Model.hh>
#include <gz/sim/Link.hh>
#include <gz/sim/Joint.hh>
#include <gz/sim/Util.hh>
#include <gz/sim/components/JointVelocity.hh>
#include <gz/transport/Node.hh>
#include <gz/msgs/stringmsg.pb.h>
#include <gz/msgs/float_v.pb.h>
#include <gz/math/Pose3.hh>

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <map>
#include <mutex>
#include <random>
#include <sstream>
#include <string>

using namespace gz;
using namespace sim;

namespace swarmsim
{

struct Rotor {
  std::string joint, link;
  double dir{1};            // +1 ccw, -1 cw (as MulticopterMotorModel turningDirection)
  Entity jointEnt{kNullEntity}, linkEnt{kNullEntity};
  double scale{1.0};        // thrust scale k
};

static std::map<std::string, std::string> parseKv(const std::string &s)
{
  std::map<std::string, std::string> m;
  std::istringstream is(s);
  std::string tok;
  while (is >> tok) {
    auto p = tok.find('=');
    if (p != std::string::npos) m[tok.substr(0, p)] = tok.substr(p + 1);
  }
  return m;
}

class SwarmEffects : public System, public ISystemConfigure, public ISystemPreUpdate
{
public:
  void Configure(const Entity &_entity, const std::shared_ptr<const sdf::Element> &_sdf,
                 EntityComponentManager &_ecm, EventManager &) override
  {
    model = Model(_entity);
    name = model.Name(_ecm);
    auto get = [&](const char *k, double d) { return _sdf->HasElement(k) ? _sdf->Get<double>(k) : d; };
    cdaH = get("cda_horizontal", 0.05);
    cdaV = get("cda_vertical", 0.10);
    rho = get("air_density", 1.15);
    kf = get("motor_constant", 8.54858e-06);
    km = get("moment_constant", 0.016);
    cRotorDrag = get("rotor_drag_coefficient", 8.06428e-05);
    slowdown = get("rotor_velocity_slowdown", 10.0);
    z0 = get("roughness_length", 0.05);
    seed = static_cast<unsigned>(get("seed", 1));
    for (int i = 0; i < 4; ++i) {
      Rotor r;
      r.joint = "rotor_" + std::to_string(i) + "_joint";
      r.link = "rotor_" + std::to_string(i);
      r.dir = (i < 2) ? 1.0 : -1.0;   // x500: rotors 0, 1 ccw; 2, 3 cw
      rotors.push_back(r);
    }
    rng.seed(seed * 7919u + static_cast<unsigned>(std::hash<std::string>{}(name) & 0xffff));

    node.Subscribe("/swarm/wind", &SwarmEffects::OnWind, this);
    node.Subscribe("/model/" + name + "/swarm/thrust", &SwarmEffects::OnThrust, this);
    pub = node.Advertise<msgs::Float_V>("/model/" + name + "/swarm/air");
    gzmsg << "[SwarmEffects] " << name << ": wind + thrust effects ready" << std::endl;
  }

  void PreUpdate(const UpdateInfo &_info, EntityComponentManager &_ecm) override
  {
    if (_info.paused) return;
    const double dt = std::chrono::duration<double>(_info.dt).count();
    const double t = std::chrono::duration<double>(_info.simTime).count();
    if (dt <= 0) return;

    if (base == kNullEntity) {
      base = model.LinkByName(_ecm, "base_link");
      if (base == kNullEntity) return;
      Link(base).EnableVelocityChecks(_ecm, true);
      for (auto &r : rotors) {
        r.jointEnt = model.JointByName(_ecm, r.joint);
        r.linkEnt = model.LinkByName(_ecm, r.link);
        if (r.jointEnt != kNullEntity) Joint(r.jointEnt).EnableVelocityCheck(_ecm, true);
      }
      auto p = Link(base).WorldPose(_ecm);
      if (p) groundZ = p->Pos().Z() - 0.24;   // base_link sits 0.24 m above the model origin
      return;
    }

    Link baseLink(base);
    auto pose = baseLink.WorldPose(_ecm);
    auto vel = baseLink.WorldLinearVelocity(_ecm);
    if (!pose || !vel) return;

    std::lock_guard<std::mutex> lock(mtx);

    // ---- air velocity at the drone (world ENU) ----
    const double h = std::max(0.3, pose->Pos().Z() - 0.24 - groundZ);   // above the spawn ground
    math::Vector3d wind(0, 0, 0);
    double turbU = 0, turbV = 0, turbW = 0, gustSpeed = 0;
    if (enabled) {
      // steady wind: logarithmic profile, speed given at 6.1 m (20 ft, MIL-F-8785C reference)
      const double fromRad = dirDeg * M_PI / 180.0;
      const math::Vector3d toDir(-std::sin(fromRad), -std::cos(fromRad), 0);   // blowing towards
      const double prof = std::log(std::max(h, z0 * 1.01) / z0) / std::log(6.1 / z0);
      const double wMean = speed * std::max(0.0, prof);
      wind = toDir * wMean;

      // Dryden turbulence, MIL-F-8785C low altitude (h < 1000 ft), lengths and intensities in ft
      if (sigmaW20 > 0) {
        const double hFt = std::max(10.0, h / 0.3048);
        const double Lu = hFt / std::pow(0.177 + 0.000823 * hFt, 1.2) * 0.3048;
        const double Lw = hFt * 0.3048;
        const double sw = sigmaW20;                                  // 0.1 * W20 (set by turb)
        const double su = sw / std::pow(0.177 + 0.000823 * hFt, 0.4);
        const double V = std::max(1.0, (vel.value() - wind).Length());   // airspeed through the field
        const double tu = Lu / V, tw = Lw / V;
        // u: first-order form; v, w: (1 + sqrt3 tau s) / (1 + tau s)^2 forms. Driving white noise
        // scaled so the stationary standard deviations are su (u, v) and sw (w).
        std::normal_distribution<double> n(0.0, 1.0);
        du += (-du + std::sqrt(2 * su * su * tu / dt) * n(rng)) / tu * dt;
        for (int k = 0; k < 2; ++k) {
          const double s = (k == 0) ? su : sw, tau = (k == 0) ? tu : tw;
          auto &a = (k == 0) ? va : wa;
          auto &b = (k == 0) ? vb : wb;
          a += (-a + std::sqrt(s * s * tau / dt) * n(rng)) / tau * dt;
          b += (-b + a) / tau * dt;
        }
        turbU = du;
        turbV = vb + std::sqrt(3.0) * (va - vb);
        turbW = wb + std::sqrt(3.0) * (wa - wb);
        // u along the mean wind (or east if calm), v to its left, w up
        math::Vector3d ex = wMean > 0.1 ? toDir : math::Vector3d(1, 0, 0);
        math::Vector3d ey(-ex.Y(), ex.X(), 0);
        wind += ex * turbU + ey * turbV + math::Vector3d(0, 0, turbW);
      }

      // random gusts (Poisson) and commanded gusts: 1-cosine shape over their duration
      if (gustRate > 0 && gustAmp > 0) {
        std::uniform_real_distribution<double> u01(0.0, 1.0);
        if (u01(rng) < gustRate / 60.0 * dt) {
          gusts.push_back({t, 2.0 + 4.0 * u01(rng), gustAmp * (0.4 + 0.6 * u01(rng)), dirDeg + 40 * (u01(rng) - 0.5)});
        }
      }
      for (auto it = gusts.begin(); it != gusts.end();) {
        const double age = t - it->t0;
        if (age > it->dur) { it = gusts.erase(it); continue; }
        const double g = 0.5 * it->amp * (1 - std::cos(2 * M_PI * age / it->dur));
        const double gr = it->dir * M_PI / 180.0;
        wind += math::Vector3d(-std::sin(gr), -std::cos(gr), 0) * g;
        gustSpeed += g;
        ++it;
      }
    }

    // ---- forces ----
    math::Vector3d drag(0, 0, 0);
    if (enabled) {
      const math::Vector3d vRel = vel.value() - wind;
      const math::Vector3d vRelBody = pose->Rot().RotateVectorReverse(vRel);
      math::Vector3d fb(-0.5 * rho * cdaH * std::abs(vRelBody.X()) * vRelBody.X(),
                        -0.5 * rho * cdaH * std::abs(vRelBody.Y()) * vRelBody.Y(),
                        -0.5 * rho * cdaV * std::abs(vRelBody.Z()) * vRelBody.Z());
      drag = pose->Rot().RotateVector(fb);
      baseLink.AddWorldForce(_ecm, drag);
    }

    for (auto &r : rotors) {
      if (r.jointEnt == kNullEntity || r.linkEnt == kNullEntity) continue;
      auto jv = Joint(r.jointEnt).Velocity(_ecm);
      if (!jv || jv->empty()) continue;
      const double w = jv->at(0) * slowdown;               // real rotor speed [rad/s]
      Link rl(r.linkEnt);
      auto rp = rl.WorldPose(_ecm);
      if (!rp) continue;
      const math::Vector3d axis = rp->Rot().RotateVector(math::Vector3d(0, 0, 1));
      math::Vector3d f(0, 0, 0), m(0, 0, 0);
      if (enabled) {   // rotor drag from the wind's in-plane component
        math::Vector3d wPlane = wind - axis * wind.Dot(axis);
        f += wPlane * (std::abs(w) * cRotorDrag);
      }
      if (r.scale < 0.999) {
        const double thrust = kf * w * w;
        f += axis * (-(1.0 - r.scale) * thrust);
        m += axis * ((1.0 - r.scale) * r.dir * km * thrust);   // undo the same share of drag moment
      }
      if (f.Length() > 0 || m.Length() > 0) rl.AddWorldWrench(_ecm, f, m);
    }

    // ---- telemetry ----
    if (t - lastPub >= 0.04) {
      lastPub = t;
      msgs::Float_V out;
      for (double v : {t, wind.X(), wind.Y(), wind.Z(), drag.X(), drag.Y(), drag.Z(), h, turbU, turbV, turbW, gustSpeed})
        out.add_data(static_cast<float>(v));
      pub.Publish(out);
    }
  }

private:
  void OnWind(const msgs::StringMsg &_msg)
  {
    std::lock_guard<std::mutex> lock(mtx);
    auto kv = parseKv(_msg.data());
    auto num = [&](const char *k, double &dst) { if (kv.count(k)) dst = std::stod(kv[k]); };
    num("speed", speed);
    num("dir", dirDeg);
    num("gust_rate", gustRate);
    num("gust_amp", gustAmp);
    if (kv.count("enable")) enabled = kv["enable"] != "0";
    if (kv.count("seed")) rng.seed(std::stoul(kv["seed"]) * 7919u + static_cast<unsigned>(std::hash<std::string>{}(name) & 0xffff));
    if (kv.count("turb")) {
      const std::string s = kv["turb"];
      // sigma_w = 0.1 * W20, W20 = wind at 20 ft: light 15 kt, moderate 30 kt, severe 45 kt (MIL-F-8785C)
      if (s == "none") sigmaW20 = 0;
      else if (s == "light") sigmaW20 = 0.1 * 15 * 0.5144;
      else if (s == "moderate") sigmaW20 = 0.1 * 30 * 0.5144;
      else if (s == "severe") sigmaW20 = 0.1 * 45 * 0.5144;
      else sigmaW20 = std::stod(s);
    }
    if (kv.count("gust")) {   // amplitude,dir,duration
      double a = 0, d = dirDeg, dur = 3;
      std::replace(kv["gust"].begin(), kv["gust"].end(), ',', ' ');
      std::istringstream is(kv["gust"]);
      is >> a >> d >> dur;
      gusts.push_back({-1, std::max(0.5, dur), a, d});
      pendingStart = true;
    }
    gzmsg << "[SwarmEffects] " << name << ": wind " << _msg.data() << std::endl;
    if (pendingStart) { for (auto &g : gusts) if (g.t0 < 0) g.t0 = lastPub; pendingStart = false; }
  }

  void OnThrust(const msgs::StringMsg &_msg)
  {
    std::lock_guard<std::mutex> lock(mtx);
    for (auto &[k, v] : parseKv(_msg.data())) {
      const double s = std::clamp(std::stod(v), 0.0, 1.0);
      if (k == "all") for (auto &r : rotors) r.scale = s;
      else { int i = std::stoi(k); if (i >= 0 && i < (int)rotors.size()) rotors[i].scale = s; }
    }
    gzmsg << "[SwarmEffects] " << name << ": thrust " << _msg.data() << std::endl;
  }

  struct Gust { double t0, dur, amp, dir; };

  Model model{kNullEntity};
  std::string name;
  Entity base{kNullEntity};
  std::vector<Rotor> rotors;
  double groundZ{0};
  double cdaH{0.05}, cdaV{0.1}, rho{1.15}, kf{8.54858e-06}, km{0.016}, cRotorDrag{8.06428e-05};
  double slowdown{10}, z0{0.05};
  unsigned seed{1};
  bool enabled{true};
  double speed{0}, dirDeg{270}, sigmaW20{0}, gustRate{0}, gustAmp{0};
  double du{0}, va{0}, vb{0}, wa{0}, wb{0};
  std::vector<Gust> gusts;
  bool pendingStart{false};
  double lastPub{0};
  std::mt19937 rng;
  std::mutex mtx;
  transport::Node node;
  transport::Node::Publisher pub;
};

}  // namespace swarmsim

GZ_ADD_PLUGIN(swarmsim::SwarmEffects, gz::sim::System, gz::sim::ISystemConfigure, gz::sim::ISystemPreUpdate)
GZ_ADD_PLUGIN_ALIAS(swarmsim::SwarmEffects, "swarmsim::SwarmEffects")
