// D-006 measurement: subscribe to every dashboard topic through one WebSocket bridge for S seconds
// and report messages/s, MB/s per kind, payload sizes and the bridge process's CPU.
//   node scripts/bridge_compare.mjs foxglove|rosbridge-cbor|rosbridge-json [seconds] [drones]
import { readFileSync, readdirSync } from 'node:fs';
import WebSocket from 'ws';
import { FoxgloveClient } from '@foxglove/ws-protocol';
import { decode as cborDecode } from 'cbor-x';

// foxglove_bridge 3.x (Foxglove SDK) accepts only this subprotocol; the messages are unchanged.
const FOXGLOVE_SUBPROTOCOL = 'foxglove.sdk.v1';
const mode = process.argv[2] ?? 'foxglove';
const S = Number(process.argv[3] ?? 30);
const N = Number(process.argv[4] ?? 6);
const mappers = Number(process.env.MAPPERS ?? N);
const topics = ['/swarm/telemetry'];
for (let k = 1; k <= N; k++) {
  topics.push(`/dash/drone_${k}/image`);
  if (k <= mappers) topics.push(`/dash/drone_${k}/cloud`);
}
const kindOf = (t) => (t.endsWith('/image') ? 'image' : t.endsWith('/cloud') ? 'cloud' : 'telemetry');
const stats = { telemetry: { n: 0, bytes: 0 }, image: { n: 0, bytes: 0 }, cloud: { n: 0, bytes: 0 } };
const checks = {};
let measuring = false;

// CPU of the bridge process(es): utime+stime from /proc/<pid>/stat
const pattern = mode === 'foxglove' ? 'foxglove_bridge' : 'rosbridge_websocket';
function bridgePids() {
  return readdirSync('/proc').filter((p) => /^\d+$/.test(p)).filter((p) => {
    try { return readFileSync(`/proc/${p}/cmdline`, 'utf8').includes(pattern); } catch { return false; }
  });
}
function cpuTicks(pids) {
  let t = 0;
  for (const p of pids) {
    try { const f = readFileSync(`/proc/${p}/stat`, 'utf8').split(') ')[1].split(' '); t += Number(f[11]) + Number(f[12]); } catch {}
  }
  return t;
}

function count(topic, bytes) {
  if (!measuring) return;
  const s = stats[kindOf(topic)];
  s.n++; s.bytes += bytes;
}

async function runFoxglove() {
  const ws = new WebSocket('ws://localhost:8765', [FOXGLOVE_SUBPROTOCOL]);
  ws.binaryType = 'arraybuffer';
  const client = new FoxgloveClient({ ws });
  const subs = new Map();
  client.on('advertise', (chs) => {
    for (const ch of chs) if (topics.includes(ch.topic) && ![...subs.values()].includes(ch.topic)) subs.set(client.subscribe(ch.id), ch.topic);
  });
  client.on('message', ({ subscriptionId, data }) => {
    const t = subs.get(subscriptionId);
    if (!t) return;
    count(t, data.byteLength);
    if (!checks[kindOf(t)]) checks[kindOf(t)] = { encoding: 'cdr', bytes: data.byteLength };
  });
  return () => client.close();
}

async function runRosbridge(compression) {
  const ws = new WebSocket('ws://localhost:9090');
  ws.binaryType = 'arraybuffer';
  const types = { telemetry: 'std_msgs/msg/String', image: 'sensor_msgs/msg/CompressedImage', cloud: 'sensor_msgs/msg/PointCloud2' };
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  for (const t of topics) ws.send(JSON.stringify({ op: 'subscribe', topic: t, type: types[kindOf(t)], compression }));
  ws.on('message', (data, isBinary) => {
    const len = data.byteLength ?? data.length;
    let msg;
    try { msg = isBinary ? cborDecode(new Uint8Array(data)) : JSON.parse(data.toString()); } catch { return; }
    if (msg?.op !== 'publish') return;
    count(msg.topic, len);
    const k = kindOf(msg.topic);
    if (!checks[k]) {
      const d = msg.msg?.data;
      checks[k] = { encoding: isBinary ? 'cbor' : 'json', bytes: len,
        data_field: typeof d === 'string' ? `string(${d.length})` : d?.constructor?.name + `(${d?.length})` };
    }
  });
  return () => ws.close();
}

const close = mode === 'foxglove' ? await runFoxglove()
  : await runRosbridge(mode === 'rosbridge-cbor' ? 'cbor' : 'none');
await new Promise((r) => setTimeout(r, 4000));                 // let subscriptions settle
const pids = bridgePids();
const c0 = cpuTicks(pids), t0 = performance.now();
measuring = true;
await new Promise((r) => setTimeout(r, S * 1000));
measuring = false;
const c1 = cpuTicks(pids), dt = (performance.now() - t0) / 1000;
close();
const hz = 100; // USER_HZ
const out = { bridge: mode, seconds: Math.round(dt), drones: N, bridge_cpu_pct_of_one_core: Math.round(((c1 - c0) / hz / dt) * 1000) / 10, kinds: {}, sample: checks };
let total = 0;
for (const [k, s] of Object.entries(stats)) {
  total += s.bytes;
  out.kinds[k] = { msgs_per_s: Math.round((s.n / dt) * 10) / 10, kB_per_msg: s.n ? Math.round(s.bytes / s.n / 100) / 10 : null, MB_per_s: Math.round((s.bytes / dt / 1e6) * 1000) / 1000 };
}
out.total_MB_per_s = Math.round((total / dt / 1e6) * 1000) / 1000;
console.log('BRIDGE ' + JSON.stringify(out));
setTimeout(() => process.exit(0), 200);
