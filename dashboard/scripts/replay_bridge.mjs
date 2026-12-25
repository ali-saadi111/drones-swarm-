// Stand-in for foxglove_bridge + the replay node, without ROS: plays a recorded dashboard bag
// (MCAP, uncompressed, as tools/bag_downsample.py writes it) to the dashboard over the same
// WebSocket protocol, so the UI can be developed and filmed on any machine with Node.
//   node scripts/replay_bridge.mjs [BAG.mcap] [--port 8765] [--rate 1] [--paused] [--manual]
// Same /replay/state and /replay/control as ros2_ws/.../replay.py (play, pause, toggle, seek,
// rate). --manual: the bag time moves only on {"cmd": "advance", "dt": s} (for frame-stepped
// video capture), never on the wall clock.
import { readFileSync } from 'node:fs';
import { basename, dirname } from 'node:path';
import { WebSocketServer } from 'ws';
import foxglove from '@foxglove/ws-protocol';
const { FoxgloveServer } = foxglove;
import { McapStreamReader } from '@mcap/core';

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const BAG = args.find((a) => a.endsWith('.mcap')) ?? '../bags/demo/signature/signature_0.mcap';
const PORT = Number(opt('--port', 8765));
const MANUAL = args.includes('--manual');
let rate = Number(opt('--rate', 1));
let playing = !args.includes('--paused') && !MANUAL;

const STATE_TOPICS = ['/swarm/env_state', '/swarm/sim_state', '/gcs/map_preview', '/swarm/telemetry'];
const EVENT_TOPICS = ['/gcs/events', '/swarm/events'];

// ---- read the bag ------------------------------------------------------------------------
const reader = new McapStreamReader();
reader.append(readFileSync(BAG));
const schemas = new Map(), channels = new Map(), msgs = [];
for (let r; (r = reader.nextRecord()); ) {
  if (r.type === 'Schema') schemas.set(r.id, r);
  else if (r.type === 'Channel') channels.set(r.id, r);
  else if (r.type === 'Message') msgs.push({ ts: r.logTime, ch: r.channelId, data: r.data });
}
msgs.sort((a, b) => (a.ts < b.ts ? -1 : a.ts > b.ts ? 1 : 0));
const t0 = msgs[0].ts, dur = Number(msgs.at(-1).ts - t0) * 1e-9;
for (const m of msgs) m.pos = Number(m.ts - t0) * 1e-9;

// CDR std_msgs/String
const strOf = (d) => { const v = new DataView(d.buffer, d.byteOffset, d.byteLength); const n = v.getUint32(4, true); return new TextDecoder().decode(d.subarray(8, 8 + n - 1)); };
const cdrStr = (s) => { const b = new TextEncoder().encode(s); const o = new Uint8Array(8 + b.length + 1); o.set([0, 1, 0, 0]); new DataView(o.buffer).setUint32(4, b.length + 1, true); o.set(b, 8); return o; };

const topicOf = (m) => channels.get(m.ch).topic;
const marks = [];
for (const m of msgs) {
  const tp = topicOf(m);
  if (!EVENT_TOPICS.includes(tp)) continue;
  try {
    const e = JSON.parse(strOf(m.data));
    if (tp === '/gcs/events') marks.push({ pos: +m.pos.toFixed(2), t: e.t ?? null, severity: ['critical', 'warning'].includes(e.severity) ? e.severity : 'info', text: e.ev ?? '' });
    else marks.push({ pos: +m.pos.toFixed(2), t: e.t_sim ?? null, severity: e.ok ? 'warning' : 'critical', text: `${e.target}: ${String(e.action ?? '').replace(/_/g, ' ')}` });
  } catch { /* not JSON */ }
}
const name = basename(dirname(BAG));
console.log(`replay ${BAG}: ${dur.toFixed(0)} s, ${channels.size} topics, ${msgs.length} messages, ${marks.length} events`);

// ---- serve -------------------------------------------------------------------------------
class Server extends FoxgloveServer {
  handleProtocols(protocols) { for (const p of protocols) if (p === 'foxglove.sdk.v1' || p === FoxgloveServer.SUPPORTED_SUBPROTOCOL) return p; return false; }
}
const server = new Server({ name: 'swarmsim replay (no ROS)', capabilities: ['clientPublish'], supportedEncodings: ['cdr'] });
const advertised = new Map();                // topic -> server channel id
const msgDef = (s) => new TextDecoder().decode(s.data);
for (const c of channels.values()) {
  if (c.topic === '/clock') continue;
  const s = schemas.get(c.schemaId);
  advertised.set(c.topic, server.addChannel({ topic: c.topic, encoding: 'cdr', schemaName: s.name, schema: msgDef(s), schemaEncoding: 'ros2msg' }));
}
const stateCh = server.addChannel({ topic: '/replay/state', encoding: 'cdr', schemaName: 'std_msgs/msg/String', schema: 'string data', schemaEncoding: 'ros2msg' });
const subs = new Map();                       // chanId -> Set(subscriptionKey)
server.on('subscribe', (id) => { subs.set(id, (subs.get(id) ?? 0) + 1); });
server.on('unsubscribe', (id) => { subs.set(id, Math.max(0, (subs.get(id) ?? 1) - 1)); });
const stamp = () => process.hrtime.bigint();
const send = (topic, data) => { const id = advertised.get(topic); if (id != null && subs.get(id)) server.sendMessage(id, stamp(), data); };

let pos = 0, next = 0, epoch = 0, simT = null;
const state = () => { if (subs.get(stateCh)) server.sendMessage(stateCh, stamp(), cdrStr(JSON.stringify({ pos: +pos.toFixed(2), dur: +dur.toFixed(2), playing, rate, sim_t: simT == null ? null : +simT.toFixed(2), epoch, bag: name, marks }))); };

function emitUntil(p) {
  while (next < msgs.length && msgs[next].pos <= p) {
    const m = msgs[next++], tp = topicOf(m);
    if (tp === '/clock') { const v = new DataView(m.data.buffer, m.data.byteOffset); simT = v.getInt32(4, true) + v.getUint32(8, true) * 1e-9; continue; }
    send(tp, m.data);
  }
}
function seek(p) {
  pos = Math.max(0, Math.min(dur, p));
  epoch++;
  state();
  setTimeout(() => {
    const last = new Map();
    let i = 0;
    for (; i < msgs.length && msgs[i].pos <= pos; i++) {
      const tp = topicOf(msgs[i]);
      if (EVENT_TOPICS.includes(tp)) send(tp, msgs[i].data);
      else last.set(tp, msgs[i]);
    }
    for (const [tp, m] of last) {
      if (tp === '/clock') { const v = new DataView(m.data.buffer, m.data.byteOffset); simT = v.getInt32(4, true) + v.getUint32(8, true) * 1e-9; }
      else if (STATE_TOPICS.includes(tp) || tp.startsWith('/dash/')) send(tp, m.data);
    }
    next = i;
    state();
  }, MANUAL ? 0 : 300);
}

const outCh = new Map();
server.on('advertise', (ch) => outCh.set(ch.id, ch.topic));
server.on('message', ({ channel, data }) => {
  const topic = channel?.topic ?? outCh.get(channel?.id);
  if (topic !== '/replay/control') return;
  let c; try { c = JSON.parse(strOf(data)); } catch { return; }
  if ('rate' in c) rate = Math.max(0.1, Math.min(8, Number(c.rate)));
  if (c.cmd === 'play') { if (pos >= dur - 0.05) seek(0); playing = true; }
  else if (c.cmd === 'pause') playing = false;
  else if (c.cmd === 'toggle') playing = !playing;
  else if (c.cmd === 'seek') seek(Number(c.pos ?? 0));
  else if (c.cmd === 'advance') { pos = Math.min(dur, pos + Number(c.dt ?? 0)); emitUntil(pos); }
  state();
});

let wall = performance.now();
setInterval(() => {
  const now = performance.now(), dt = (now - wall) / 1000; wall = now;
  if (!playing || MANUAL) return;
  pos = Math.min(dur, pos + dt * rate);
  emitUntil(pos);
  if (pos >= dur) playing = false;
}, 20);
setInterval(state, 250);

const wss = new WebSocketServer({ port: PORT, handleProtocols: (p) => server.handleProtocols(p) });
wss.on('connection', (ws, req) => server.handleConnection(ws, `${req.socket.remoteAddress}:${req.socket.remotePort}`));
console.log(`listening on ws://localhost:${PORT}${MANUAL ? ' (manual clock)' : ''}`);
