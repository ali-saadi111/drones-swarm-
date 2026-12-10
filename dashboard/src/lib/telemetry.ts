'use client';
// Live telemetry from the foxglove_bridge WebSocket (DECISIONS D-006): /swarm/telemetry is a
// std_msgs/String carrying JSON, published at 4 Hz by the dashboard_feed node.
import { FoxgloveClient } from '@foxglove/ws-protocol';
import { useEffect, useRef, useState } from 'react';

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
// Phase 4: what was injected (/swarm/events) and what is in effect (/swarm/env_state).
export type EnvEvent = { t_sim: number; target: string; action: string; args: string; ok: boolean; message: string; source?: string };
export type EnvState = {
  wind: { speed: number; dir: number; turb: string; gust_rate: number; gust_amp: number };
  weather: { rain: number; fog_visibility_m: number | null; light: number };
  drones: Record<string, { gps: string; motor_off: number | null; comms: string; camera: string; lidar: string }>;
};
export type InjectResult = { ok: boolean; message: string };
// Phase 5: the ground station's merged map, thinned server-side (/gcs/map_preview).
export type MapPreview = {
  t: number; reference: { lat: number; lon: number; alt: number }; cell_m: number; voxels_full: number;
  points: [number, number, number][];                       // mission ENU (m), occupied cells
  area: [number, number][] | null;                          // survey rectangle (ENU)
  footprints: [number, [number, number][]][];               // [drone, photo footprint (ENU)]
  coverage: { covered: number; photos: number; by_drone: Record<string, number> } | null;
  drones: Record<string, { st: string; p: number[] | null; q: number[]; done: number[] }>;
};
export type Frame = { t: number; mode: string; drones: Drone[]; receivedAt: number };
export type Link = 'connecting' | 'live' | 'offline';

// Position history for interpolated markers: last two samples per drone.
export type Track = { a?: { t: number; lat: number; lon: number }; b?: { t: number; lat: number; lon: number } };

const TOPIC = '/swarm/telemetry';
const T_EVENTS = '/swarm/events';
const T_ENV = '/swarm/env_state';
const T_MAP = '/gcs/map_preview';
const SRV_INJECT = '/swarm/inject';
// foxglove_bridge 3.x (built on the Foxglove SDK) accepts only this WebSocket subprotocol; the
// message format is the one @foxglove/ws-protocol implements.
const FOXGLOVE_SUBPROTOCOL = 'foxglove.sdk.v1';

// CDR request for swarmsim_interfaces/srv/Inject: three strings (target, action, args).
function encodeCdrStrings(parts: string[]): Uint8Array {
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

// CDR response: bool ok, then string message (aligned to 4 after the header).
function decodeInjectResponse(data: ArrayBufferView): InjectResult {
  const v = new DataView(data.buffer, data.byteOffset, data.byteLength);
  const le = v.getUint8(1) === 1;
  const ok = v.getUint8(4) !== 0;
  const off = 4 + 4;                                     // bool at 0, string length at 4 (relative)
  const len = v.getUint32(off, le);
  const bytes = new Uint8Array(v.buffer, v.byteOffset + off + 4, Math.max(0, len - 1));
  return { ok, message: new TextDecoder().decode(bytes) };
}

function decodeCdrString(data: ArrayBufferView): string {
  const view = new DataView(data.buffer, data.byteOffset, data.byteLength);
  // CDR: 4-byte encapsulation header (byte 1: 1 = little endian), uint32 length incl. NUL, bytes.
  const le = view.getUint8(1) === 1;
  const len = view.getUint32(4, le);
  const bytes = new Uint8Array(view.buffer, view.byteOffset + 8, Math.max(0, len - 1));
  return new TextDecoder().decode(bytes);
}

export function bridgeUrl() {
  const host = typeof window === 'undefined' ? 'localhost' : window.location.hostname || 'localhost';
  const fromQuery = typeof window === 'undefined' ? null : new URLSearchParams(window.location.search).get('ws');
  return fromQuery || `ws://${host}:8765`;
}

export function useTelemetry(uiHz = 4) {
  const [frame, setFrame] = useState<Frame | null>(null);
  const [link, setLink] = useState<Link>('connecting');
  const tracks = useRef<Map<number, Track>>(new Map());
  const latest = useRef<Frame | null>(null);
  const [events, setEvents] = useState<EnvEvent[]>([]);
  const [env, setEnv] = useState<EnvState | null>(null);
  const [canInject, setCanInject] = useState(false);
  const clientRef = useRef<FoxgloveClient | null>(null);
  const injectId = useRef<number | null>(null);
  const pending = useRef<Map<number, (r: InjectResult) => void>>(new Map());
  const callSeq = useRef(1);
  const mapPreview = useRef<MapPreview | null>(null);
  const [mapInfo, setMapInfo] = useState<{ voxels: number; covered: number | null; photos: number; states: Record<string, string> } | null>(null);

  useEffect(() => {
    let client: FoxgloveClient | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let closed = false;

    const connect = () => {
      setLink((l) => (l === 'live' ? 'connecting' : l));
      const ws = new WebSocket(bridgeUrl(), [FOXGLOVE_SUBPROTOCOL]);
      // The browser WebSocket satisfies the client's IWebSocket at runtime; its typings differ
      // only in how ArrayBufferView generics are spelled.
      client = new FoxgloveClient({ ws: ws as unknown as ConstructorParameters<typeof FoxgloveClient>[0]['ws'] });
      clientRef.current = client;
      let sub: number | null = null;
      const extra = new Map<number, string>();          // subscription id -> topic (events, env)
      client.on('open', () => setLink('live'));
      client.on('advertise', (channels) => {
        for (const ch of channels) {
          if (ch.encoding !== 'cdr') continue;
          if (ch.topic === TOPIC && sub == null) sub = client!.subscribe(ch.id);
          else if ((ch.topic === T_EVENTS || ch.topic === T_ENV || ch.topic === T_MAP) && ![...extra.values()].includes(ch.topic))
            extra.set(client!.subscribe(ch.id), ch.topic);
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
        const topic = extra.get(subscriptionId);
        if (topic) {
          try {
            const obj = JSON.parse(decodeCdrString(data));
            if (topic === T_MAP) {
              const m = obj as MapPreview;
              mapPreview.current = m;
              setMapInfo({ voxels: m.voxels_full, covered: m.coverage?.covered ?? null, photos: m.coverage?.photos ?? 0,
                states: Object.fromEntries(Object.entries(m.drones).map(([k, d]) => [k, d.st])) });
            } else if (topic === T_EVENTS) setEvents((ev) => [...ev.slice(-19), obj as EnvEvent]);
            else setEnv(obj as EnvState);
          } catch { /* ignore */ }
          return;
        }
        try {
          const msg = JSON.parse(decodeCdrString(data)) as Omit<Frame, 'receivedAt'>;
          const now = performance.now();
          latest.current = { ...msg, receivedAt: now };
          for (const d of msg.drones) {
            if (d.lat == null || d.lon == null) continue;
            const tr = tracks.current.get(d.id) ?? {};
            tracks.current.set(d.id, { a: tr.b, b: { t: now, lat: d.lat, lon: d.lon } });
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
        retry = setTimeout(connect, 2000);
      };
      client.on('close', down);
      client.on('error', () => undefined);
    };
    connect();

    // React state follows at uiHz (cards refresh 2-4 Hz); the map reads refs every frame.
    const tick = setInterval(() => {
      if (latest.current) setFrame(latest.current);
    }, 1000 / uiHz);

    return () => {
      closed = true;
      clearInterval(tick);
      if (retry) clearTimeout(retry);
      client?.close();
    };
  }, [uiHz]);

  // One call to /swarm/inject (Phase 4 scenario panel).
  const inject = (target: string, action: string, args = ''): Promise<InjectResult> =>
    new Promise((resolve) => {
      const c = clientRef.current, id = injectId.current;
      if (!c || id == null) { resolve({ ok: false, message: 'environment not running (tools/swarm.sh --env)' }); return; }
      const callId = callSeq.current++;
      pending.current.set(callId, resolve);
      c.sendServiceCallRequest({ serviceId: id, callId, encoding: 'cdr', data: encodeCdrStrings([target, action, args]) });
      setTimeout(() => {
        if (pending.current.delete(callId)) resolve({ ok: false, message: 'no answer within 20 s' });
      }, 20000);
    });

  return { frame, link, tracks, latest, events, env, canInject, inject, mapPreview, mapInfo };
}

// Interpolated position, drawn one telemetry period behind real time so motion is continuous.
export function interpolate(tr: Track | undefined, now: number, delayMs = 250) {
  if (!tr?.b) return null;
  if (!tr.a || tr.b.t <= tr.a.t) return { lat: tr.b.lat, lon: tr.b.lon };
  const t = now - delayMs;
  const f = Math.min(1, Math.max(0, (t - tr.a.t) / (tr.b.t - tr.a.t)));
  return { lat: tr.a.lat + (tr.b.lat - tr.a.lat) * f, lon: tr.a.lon + (tr.b.lon - tr.a.lon) * f };
}
