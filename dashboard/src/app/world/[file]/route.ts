// Serves the current world's dashboard basemap (built by tools/build_world.py into
// worlds/generated/<world>/dashboard/), for the fallback map. The world is the one in
// worlds/generated/swarm.json (written by tools/swarm_config.py at every launch), so no rebuild of
// the dashboard is needed when the world changes. Only these two files can be read.
import { readFile } from 'node:fs/promises';
import path from 'node:path';

export const dynamic = 'force-dynamic';

const FILES: Record<string, string> = { 'basemap.json': 'application/json', 'basemap.jpg': 'image/jpeg' };
const GEN = path.resolve(process.cwd(), '..', 'worlds', 'generated');

export async function GET(_req: Request, ctx: { params: Promise<{ file: string }> }) {
  const { file } = await ctx.params;
  const type = FILES[file];
  if (!type) return new Response('not found', { status: 404 });
  try {
    const swarm = JSON.parse(await readFile(path.join(GEN, 'swarm.json'), 'utf8'));
    const world = String(swarm.world ?? '');
    if (!/^[a-z0-9_-]+$/i.test(world)) return new Response('no world', { status: 404 });
    const body = await readFile(path.join(GEN, world, 'dashboard', file));
    return new Response(new Uint8Array(body), { headers: { 'content-type': type, 'cache-control': 'no-cache' } });
  } catch {
    return new Response('no basemap for this world', { status: 404 });
  }
}
