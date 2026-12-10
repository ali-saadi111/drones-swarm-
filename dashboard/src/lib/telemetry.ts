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
  age_s: number | null;
};
export type Frame = { t: number; mode: string; drones: Drone[]; receivedAt: number };
export type Link = 'connecting' | 'live' | 'offline';

// Position history for interpolated markers: last two samples per drone.
export type Track = { a?: { t: number; lat: number; lon: number }; b?: { t: number; lat: number; lon: number } };

const TOPIC = '/swarm/telemetry';
// foxglove_bridge 3.x (built on the Foxglove SDK) accepts only this WebSocket subprotocol; the
// message format is the one @foxglove/ws-protocol implements.
const FOXGLOVE_SUBPROTOCOL = 'foxglove.sdk.v1';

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
      let sub: number | null = null;
      client.on('open', () => setLink('live'));
      client.on('advertise', (channels) => {
        for (const ch of channels) {
          if (ch.topic === TOPIC && sub == null && ch.encoding === 'cdr') sub = client!.subscribe(ch.id);
        }
      });
      client.on('message', ({ data }) => {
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

  return { frame, link, tracks, latest };
}

// Interpolated position, drawn one telemetry period behind real time so motion is continuous.
export function interpolate(tr: Track | undefined, now: number, delayMs = 250) {
  if (!tr?.b) return null;
  if (!tr.a || tr.b.t <= tr.a.t) return { lat: tr.b.lat, lon: tr.b.lon };
  const t = now - delayMs;
  const f = Math.min(1, Math.max(0, (t - tr.a.t) / (tr.b.t - tr.a.t)));
  return { lat: tr.a.lat + (tr.b.lat - tr.a.lat) * f, lon: tr.a.lon + (tr.b.lon - tr.a.lon) * f };
}
