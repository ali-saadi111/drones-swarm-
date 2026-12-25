'use client';
// Everything the dashboard shows comes through this one hook, from the foxglove_bridge WebSocket
// (DECISIONS D-006). Live and replay (D-036) look the same here: the replay node republishes a
// recorded bag on the original topics, and adds /replay/state.
//   in:  /swarm/telemetry (4 Hz), /swarm/events, /swarm/env_state, /swarm/sim_state,
//        /gcs/map_preview (0.5 Hz), /gcs/events, /dash/drone_k/image (JPEG), /replay/state
//   out: /gcs/mission_cmd, /swarm/sim_control, /replay/control (std_msgs/String JSON),
//        /swarm/inject (service)
import { FoxgloveClient } from '@foxglove/ws-protocol';
import { useEffect, useRef, useState } from 'react';
import { droneStatus } from './status';

export type Drone = {
  id: number;
  role: 'mapper' | 'scout';
  armed?: boolean;
  mode?: string;
  failsafe?: boolean;
  lat?: number;
  lon?: number;
  amsl_m?: number | null;
  alt_m?: number | null;
  speed_ms?: number | null;
  vspeed_ms?: number | null;
  heading_deg?: number | null;
  roll_deg?: number;
  pitch_deg?: number;
  yaw_deg?: number;
  battery_pct?: number | null;
  voltage_v?: number | null;
  gps_fix?: number;
  gps_sats?: number;
  gps_eph_m?: number | null;
  gps_age_s?: number | null;
  gnss_lost?: boolean;
  motor_failure?: boolean;
  pos_invalid?: boolean;
  current_a?: number | null;
  battery_src?: 'model';
  age_s: number | null;
};
export type EnvEvent = { t_sim: number; target: string; action: string; args: string; ok: boolean; message: string; source?: string };
export type EnvState = {
  wind: { speed: number; dir: number; turb: string; gust_rate: number; gust_amp: number };
  weather: { rain: number; fog_visibility_m: number | null; light: number };
  drones: Record<string, { gps: string; motor_off: number | null; comms: string; camera: string; lidar: string; imu?: string; baro?: string; mag?: string; thrust?: Record<string, number> }>;
};
export type InjectResult = { ok: boolean; message: string };
export type PreviewDrone = { st: string; p: number[] | null; q: number[]; done: number[]; cur?: [number, number] | null; home?: number[] | null };
export type MapPreview = {
  t: number; reference: { lat: number; lon: number; alt: number }; cell_m: number; voxels_full: number;
  points: [number, number, number][];                       // mission ENU (m), occupied cells
  area: [number, number][] | null;                          // survey rectangle (ENU)
  footprints: [number, [number, number][]][];               // [drone, photo footprint (ENU)]
  coverage: { covered: number; photos: number; by_drone: Record<string, number> } | null;
  drones: Record<string, PreviewDrone>;
  mission?: { state: string; type: string; name?: string; standby: boolean; altitude_m?: number; separation_m?: number };
  plan?: { lanes: [number, [number, number], [number, number]][]; width_m: number | null;
    waypoints: [number, number][] | null; owner: Record<string, number> };
};
export type Frame = { t: number; mode: string; drones: Drone[]; receivedAt: number };
export type Link = 'connecting' | 'live' | 'offline';
export type Severity = 'info' | 'warning' | 'critical';
export type Alert = { id: number; t: number; severity: Severity; text: string; source: 'drone' | 'gcs' | 'env' | 'sim'; k?: number; wall: number };
export type Camera = { url: string; w: number; h: number; stamp: number; rx: number };
export type SimState = { paused: boolean; world?: string };
// injected events (/swarm/events) in plain words for the event list and the banner
const ACTION_WORDS: Record<string, string> = {
  wind: 'wind changes', calm: 'wind drops', rain: 'rain', fog: 'fog', light: 'light changes',
  comms: 'radio conditions change', comms_down: 'radio link lost', comms_up: 'radio link back',
  gps_loss: 'GPS lost', gps_restore: 'GPS back', gps_stuck: 'GPS stuck', gps_jump: 'GPS jumps',
  gps_degrade: 'GPS degraded', gps_noise: 'normal GPS noise', gps_clean: 'GPS noise off',
  imu_loss: 'IMU lost', imu_stuck: 'IMU stuck', imu_restore: 'IMU back',
  motor_off: 'motor failure', motor_restore: 'motor back', thrust: 'thrust reduced',
  battery: 'battery level set', battery_drain: 'battery draining fast', battery_fail: 'battery failure',
};
function actionWords(e: EnvEvent): string {
  const arg = (k: string) => { const m = new RegExp(`(?:^|\\s)${k}=([\\d.]+)`).exec(e.args ?? ''); return m ? Number(m[1]) : null; };
  const soc = arg('soc'), speed = arg('speed');
  if (e.action === 'battery' && soc != null) return `battery set to ${Math.round(soc * 100)} %`;
  if (e.action === 'wind' && speed != null) return `wind now ${speed} m/s`;
  return ACTION_WORDS[e.action] ?? e.action.replace(/_/g, ' ');
}
export type ReplayMark = { pos: number; t: number | null; severity: Severity; text: string };
export type ReplayState = { pos: number; dur: number; playing: boolean; rate: number; sim_t: number | null; epoch: number; bag: string; marks: ReplayMark[] };

// Position history for interpolated markers: last two samples per drone.
export type Track = { a?: { t: number; lat: number; lon: number }; b?: { t: number; lat: number; lon: number } };
// Trail: sim time, lat, lon, height above the mission reference (amsl - ref)
export type TrailPt = { t: number; lat: number; lon: number; amsl: number | null };

const T_TELEM = '/swarm/telemetry';
const T_EVENTS = '/swarm/events';
const T_ENV = '/swarm/env_state';
const T_SIM = '/swarm/sim_state';
const T_MAP = '/gcs/map_preview';
const T_GCS_EV = '/gcs/events';
const T_REPLAY = '/replay/state';
const CAM_RE = /^\/dash\/drone_(\d+)\/image$/;            // JPEG thumbnails (dashboard_feed)
const camId = (topic: string) => { const m = CAM_RE.exec(topic); return m ? parseInt(m[1], 10) : null; };
const SRV_INJECT = '/swarm/inject';
const OUT_TOPICS = ['/gcs/mission_cmd', '/swarm/sim_control', '/replay/control'] as const;
export type OutTopic = (typeof OUT_TOPICS)[number];
const TRAIL_S = 120;                // trail length (sim seconds)
// foxglove_bridge 3.x (built on the Foxglove SDK) accepts only this WebSocket subprotocol.
const FOXGLOVE_SUBPROTOCOL = 'foxglove.sdk.v1';

// ---- CDR helpers (little endian, XCDR1 as rclcpp writes it) -------------------------------
function cdrString(parts: string[]): Uint8Array {
  const enc = new TextEncoder();
  const chunks: number[] = [0, 1, 0, 0];               // encapsulation header: CDR little endian
  for (const p of parts) {
    while ((chunks.length - 4) % 4) chunks.push(0);    // align the length field to 4 (after header)
    const b = enc.encode(p);
    const n = b.length + 1;
    chunks.push(n & 255, (n >> 8) & 255, (n >> 16) & 255, (n >>> 24) & 255, ...b, 0);
  }
  return new Uint8Array(chunks);
}

class Cdr {
  v: DataView; o = 4; le: boolean;
  constructor(d: ArrayBufferView) {
    this.v = new DataView(d.buffer, d.byteOffset, d.byteLength);
    this.le = this.v.getUint8(1) === 1;
  }
  align(n: number) { while ((this.o - 4) % n) this.o++; }
  u32() { this.align(4); const x = this.v.getUint32(this.o, this.le); this.o += 4; return x; }
  i32() { this.align(4); const x = this.v.getInt32(this.o, this.le); this.o += 4; return x; }
  u8() { return this.v.getUint8(this.o++); }
  str() {
    const n = this.u32();
    const s = new TextDecoder().decode(new Uint8Array(this.v.buffer, this.v.byteOffset + this.o, Math.max(0, n - 1)));
    this.o += n;
    return s;
  }
  bytes() {
    const n = this.u32();
    const b = new Uint8Array(this.v.buffer, this.v.byteOffset + this.o, n);
    this.o += n;
    return b;
  }
}
const decodeString = (d: ArrayBufferView) => new Cdr(d).str();
function decodeInjectResponse(d: ArrayBufferView): InjectResult {
  const c = new Cdr(d);
  const ok = c.u8() !== 0;
  return { ok, message: c.str() };
}
// sensor_msgs/CompressedImage: header (stamp sec, nanosec, frame_id), format, data
function decodeCompressed(d: ArrayBufferView) {
  const c = new Cdr(d);
  const sec = c.i32(), nsec = c.u32();
  c.str();
  const format = c.str();
  const data = c.bytes();
  return { stamp: sec + nsec * 1e-9, format, data };
}

export function bridgeUrl() {
  const host = typeof window === 'undefined' ? 'localhost' : window.location.hostname || 'localhost';
  const fromQuery = typeof window === 'undefined' ? null : new URLSearchParams(window.location.search).get('ws');
  return fromQuery || `ws://${host}:8765`;
}

const SEV_OF_LEVEL: Record<string, Severity | null> = { ok: null, caution: 'warning', critical: 'critical' };

export function useTelemetry(uiHz = 4) {
  const [frame, setFrame] = useState<Frame | null>(null);
  const [link, setLink] = useState<Link>('connecting');
  const tracks = useRef<Map<number, Track>>(new Map());
  const trails = useRef<Map<number, TrailPt[]>>(new Map());
  const latest = useRef<Frame | null>(null);
  const [events, setEvents] = useState<EnvEvent[]>([]);
  const [env, setEnv] = useState<EnvState | null>(null);
  const [envAt, setEnvAt] = useState<number | null>(null);
  const [canInject, setCanInject] = useState(false);
  const clientRef = useRef<FoxgloveClient | null>(null);
  const injectId = useRef<number | null>(null);
  const outIds = useRef<Map<string, number>>(new Map());
  const pending = useRef<Map<number, (r: InjectResult) => void>>(new Map());
  const callSeq = useRef(1);
  const mapPreview = useRef<MapPreview | null>(null);
  const [preview, setPreview] = useState<{ m: MapPreview; at: number } | null>(null);
  const cameras = useRef<Map<number, Camera>>(new Map());
  const [camTopics, setCamTopics] = useState<number[]>([]);
  const [camTick, setCamTick] = useState(0);
  const [sim, setSim] = useState<SimState | null>(null);
  const [replay, setReplay] = useState<ReplayState | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const alertSeq = useRef(1);
  const lastLevel = useRef<Map<number, string>>(new Map());
  const pendingAlerts = useRef<Alert[]>([]);
  const epoch = useRef<number | null>(null);
  const t0 = useRef<number | null>(null);
  const quietUntil = useRef(0);          // no status alerts right after (re)connecting or a seek
  // drones with a fresh sample since the page opened / the last seek: until then a drone's
  // "Stale" / "No data" is the page catching up, not the drone going quiet, so it raises no alert
  const freshIds = useRef(new Set<number>());
  // sim paused (Space) or replay paused: no new telemetry is expected, so ages don't count as
  // "stale" and no status alerts are raised; 5 s of quiet after it runs again
  const frozen = useRef(false);
  const [startT, setStartT] = useState<number | null>(null);

  useEffect(() => {
    let client: FoxgloveClient | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let closed = false;
    const push = (a: Omit<Alert, 'id' | 'wall'>) => pendingAlerts.current.push({ ...a, id: alertSeq.current++, wall: performance.now() });
    const reset = () => {
      // replay seek: everything that is history starts again
      tracks.current.clear();
      trails.current.clear();
      lastLevel.current.clear();
      freshIds.current.clear();
      latest.current = null;
      t0.current = null;
      quietUntil.current = performance.now() + 5000;
      pendingAlerts.current = [];
      cameras.current.forEach((c) => URL.revokeObjectURL(c.url));
      cameras.current.clear();
      mapPreview.current = null;
      setFrame(null);
      setAlerts([]);
      setEvents([]);
      setPreview(null);
      setStartT(null);
    };

    const connect = () => {
      setLink((l) => (l === 'live' ? 'connecting' : l));
      const ws = new WebSocket(bridgeUrl(), [FOXGLOVE_SUBPROTOCOL]);
      client = new FoxgloveClient({ ws: ws as unknown as ConstructorParameters<typeof FoxgloveClient>[0]['ws'] });
      clientRef.current = client;
      const subs = new Map<number, string>();          // subscription id -> topic
      const chanTopic = new Map<number, string>();     // channel id -> topic
      client.on('open', () => {
        setLink('live');
        quietUntil.current = performance.now() + 5000;
        freshIds.current.clear();
        outIds.current.clear();
        for (const topic of OUT_TOPICS)
          outIds.current.set(topic, client!.advertise({ topic, encoding: 'cdr', schemaName: 'std_msgs/msg/String' }));
      });
      client.on('advertise', (channels) => {
        const cams: number[] = [];
        for (const ch of channels) {
          if (ch.encoding !== 'cdr') continue;
          chanTopic.set(ch.id, ch.topic);
          const want = [T_TELEM, T_EVENTS, T_ENV, T_SIM, T_MAP, T_GCS_EV, T_REPLAY].includes(ch.topic) || camId(ch.topic) != null;
          if (want && ![...subs.values()].includes(ch.topic)) subs.set(client!.subscribe(ch.id), ch.topic);
          const ck = camId(ch.topic);
          if (ck != null) cams.push(ck);
        }
        if (cams.length) setCamTopics((c) => [...new Set([...c, ...cams])].sort((a, b) => a - b));
      });
      client.on('unadvertise', (ids) => {
        for (const id of ids) {
          const topic = chanTopic.get(id);
          if (topic === T_REPLAY) setReplay(null);
          const ck = topic ? camId(topic) : null;
          if (ck != null) setCamTopics((c) => c.filter((x) => x !== ck));
          for (const [sid, t] of subs) if (t === topic) subs.delete(sid);
        }
      });
      client.on('advertiseServices', (services) => {
        for (const sv of services) if (sv.name === SRV_INJECT) { injectId.current = sv.id; setCanInject(true); }
      });
      client.on('unadvertiseServices', (ids) => {
        if (injectId.current != null && ids.includes(injectId.current)) { injectId.current = null; setCanInject(false); }
      });
      client.on('serviceCallResponse', (r) => {
        const cb = pending.current.get(r.callId);
        if (cb) { pending.current.delete(r.callId); cb(decodeInjectResponse(r.data)); }
      });
      client.on('serviceCallFailure', (r) => {
        const cb = pending.current.get(r.callId);
        if (cb) { pending.current.delete(r.callId); cb({ ok: false, message: r.message }); }
      });
      client.on('message', ({ subscriptionId, data }) => {
        const topic = subs.get(subscriptionId);
        if (!topic) return;
        try {
          const k = camId(topic);
          if (k != null) {
            const im = decodeCompressed(data);
            const blob = new Blob([im.data.slice()], { type: `image/${im.format.includes('png') ? 'png' : 'jpeg'}` });
            const url = URL.createObjectURL(blob);
            const old = cameras.current.get(k);
            const img = new Image();
            img.onload = () => {
              if (old) URL.revokeObjectURL(old.url);
              cameras.current.set(k, { url, w: img.naturalWidth, h: img.naturalHeight, stamp: im.stamp, rx: performance.now() });
            };
            img.src = url;
            return;
          }
          const obj = JSON.parse(decodeString(data));
          if (topic === T_TELEM) {
            const msg = obj as Omit<Frame, 'receivedAt'>;
            // a message that arrives after a newer one would jerk every marker back (the signature
            // recording has 103, up to ~2 s late); a bigger step back is a restarted simulator
            const back = latest.current ? latest.current.t - msg.t : 0;
            if (back > 0 && back < 10) return;
            const now = performance.now();
            latest.current = { ...msg, receivedAt: now };
            if (t0.current == null) { t0.current = msg.t; setStartT(msg.t); }
            for (const d of msg.drones) {
              if (d.lat == null || d.lon == null) continue;
              const tr = tracks.current.get(d.id) ?? {};
              tracks.current.set(d.id, { a: tr.b, b: { t: now, lat: d.lat, lon: d.lon } });
              const tl = trails.current.get(d.id) ?? [];
              const ref = mapPreview.current?.reference.alt;
              tl.push({ t: msg.t, lat: d.lat, lon: d.lon, amsl: d.amsl_m == null || ref == null ? null : d.amsl_m - ref });
              while (tl.length && tl[0].t < msg.t - TRAIL_S) tl.shift();
              trails.current.set(d.id, tl);
            }
          } else if (topic === T_MAP) {
            mapPreview.current = obj as MapPreview;
            setPreview({ m: obj as MapPreview, at: performance.now() });
          } else if (topic === T_EVENTS) {
            const e = obj as EnvEvent;
            setEvents((ev) => [...ev.slice(-49), e]);
            const ek = /^drone_(\d+)$/.exec(e.target);
            push({ t: e.t_sim, severity: e.ok ? 'warning' : 'critical', source: 'env', k: ek ? Number(ek[1]) : undefined,
              text: `${e.target === 'world' ? 'World' : e.target === 'all' ? 'All drones' : e.target.replace('drone_', 'Drone ')}: ${actionWords(e)}${e.ok ? '' : ' (failed: ' + e.message + ')'}` });
          } else if (topic === T_GCS_EV) {
            const e = obj as { t: number; severity: Severity; ev: string; k?: number };
            push({ t: e.t, severity: e.severity, source: 'gcs', text: e.ev.charAt(0).toUpperCase() + e.ev.slice(1), k: e.k });
          } else if (topic === T_ENV) {
            setEnv(obj as EnvState);
            setEnvAt(performance.now());
          } else if (topic === T_SIM) {
            setSim((prev) => {
              const s = obj as SimState;
              frozen.current = s.paused;
              if (prev && prev.paused !== s.paused) quietUntil.current = performance.now() + 5000;
              if (prev && prev.paused !== s.paused)
                push({ t: latest.current?.t ?? 0, severity: 'info', source: 'sim', text: s.paused ? 'Simulation paused' : 'Simulation resumed' });
              return s;
            });
          } else if (topic === T_REPLAY) {
            const r = obj as ReplayState;
            if (epoch.current != null && r.epoch !== epoch.current) reset();
            epoch.current = r.epoch;
            if (frozen.current !== !r.playing) quietUntil.current = performance.now() + 5000;
            frozen.current = !r.playing;
            setReplay(r);
          }
        } catch {
          /* ignore a malformed message */
        }
      });
      const down = () => {
        if (closed) return;
        setLink('offline');
        injectId.current = null;
        setCanInject(false);
        setCamTopics([]);
        setReplay(null);
        retry = setTimeout(connect, 2000);
      };
      client.on('close', down);
      client.on('error', () => undefined);
    };
    connect();

    // React state follows at uiHz; the map and 3D view read refs every frame. Status alerts are
    // derived here from the same frame the cards render, so a card and its timeline marker change
    // in the same commit.
    const tick = setInterval(() => {
      const f = latest.current;
      if (f) {
        for (const d of f.drones) {
          const age = d.age_s == null ? null : d.age_s + (frozen.current ? 0 : (performance.now() - f.receivedAt) / 1000);
          const st = droneStatus(d, age);
          if (age != null && age <= 1.5) freshIds.current.add(d.id);
          const prev = lastLevel.current.get(d.id);
          // one alert per condition: the stale counter and PX4's failsafe after a critical battery
          // (its expected consequence, already named in the first alert) do not raise new ones
          const key = `${st.level}:${st.word.replace(/ \d+ s$/, '').replace(/^(Battery critical) · failsafe$/, '$1')}`;
          if (prev !== key) {
            lastLevel.current.set(d.id, key);
            if (frozen.current || performance.now() < quietUntil.current) continue;
            if (/No data|Stale/.test(st.word) && !freshIds.current.has(d.id)) continue;
            const sev = SEV_OF_LEVEL[st.level];
            if (sev && prev !== undefined) push({ t: f.t, severity: sev, source: 'drone', k: d.id, text: `Drone ${d.id}: ${st.word.replace(/ \d+ s$/, '')}` });
            else if (!sev && prev && !prev.startsWith('ok') && !/No data|Stale/.test(prev)) push({ t: f.t, severity: 'info', source: 'drone', k: d.id, text: `Drone ${d.id}: OK again` });
          }
        }
        setFrame(f);
      }
      if (pendingAlerts.current.length) {
        const add = pendingAlerts.current;
        pendingAlerts.current = [];
        setAlerts((a) => [...a, ...add].slice(-300));
      }
      setCamTick((x) => x + 1);
    }, 1000 / uiHz);

    return () => {
      closed = true;
      clearInterval(tick);
      if (retry) clearTimeout(retry);
      client?.close();
    };
  }, [uiHz]);

  const inject = (target: string, action: string, args = ''): Promise<InjectResult> =>
    new Promise((resolve) => {
      const c = clientRef.current, id = injectId.current;
      if (!c || id == null) { resolve({ ok: false, message: 'environment not running (tools/swarm.sh --env)' }); return; }
      const callId = callSeq.current++;
      pending.current.set(callId, resolve);
      c.sendServiceCallRequest({ serviceId: id, callId, encoding: 'cdr', data: cdrString([target, action, args]) });
      setTimeout(() => {
        if (pending.current.delete(callId)) resolve({ ok: false, message: 'no answer within 20 s' });
      }, 20000);
    });

  // Publish JSON on one of the dashboard's own topics; false if not connected.
  const publish = (topic: OutTopic, obj: unknown) => {
    const c = clientRef.current, id = outIds.current.get(topic);
    if (!c || id == null) return false;
    try {
      c.sendMessage(id, cdrString([JSON.stringify(obj)]));
      return true;
    } catch {
      return false;
    }
  };

  return { frame, link, tracks, trails, latest, events, env, envAt, canInject, inject, mapPreview, preview,
    cameras, camTopics, camTick, sim, replay, alerts, publish, startT };
}

export type Swarm = ReturnType<typeof useTelemetry>;

// Interpolated position, drawn one telemetry period behind real time so motion is continuous.
export function interpolate(tr: Track | undefined, now: number, delayMs = 250) {
  if (!tr?.b) return null;
  if (!tr.a || tr.b.t <= tr.a.t) return { lat: tr.b.lat, lon: tr.b.lon };
  const t = now - delayMs;
  const f = Math.min(1, Math.max(0, (t - tr.a.t) / (tr.b.t - tr.a.t)));
  return { lat: tr.a.lat + (tr.b.lat - tr.a.lat) * f, lon: tr.a.lon + (tr.b.lon - tr.a.lon) * f };
}

// metres per degree at latitude phi (WGS84 series; cm-level over a few km)
export const RAD = Math.PI / 180;
export const mPerDegLat = (phi: number) => 111132.92 - 559.82 * Math.cos(2 * phi) + 1.175 * Math.cos(4 * phi);
export const mPerDegLon = (phi: number) => 111412.84 * Math.cos(phi) - 93.5 * Math.cos(3 * phi);
export function toEnu(ref: { lat: number; lon: number }, lat: number, lon: number): [number, number] {
  return [(lon - ref.lon) * mPerDegLon(ref.lat * RAD), (lat - ref.lat) * mPerDegLat(ref.lat * RAD)];
}
export function fromEnu(ref: { lat: number; lon: number }, e: number, n: number): [number, number] {
  return [ref.lat + n / mPerDegLat(ref.lat * RAD), ref.lon + e / mPerDegLon(ref.lat * RAD)];
}
