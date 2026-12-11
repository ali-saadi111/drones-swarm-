'use client';
// 3D view (M): the swarm over the growing merged map. Three.js, antialiased, on a dark neutral
// background whatever the theme (the map colours are tuned for it), with a ground grid at the
// mapped ground level. Mapped cells are drawn as square points one cell wide, so they read as
// voxels; their size follows the dashboard scale (+/-). Drone markers keep a fixed screen size.
// Pixel ratio capped at 2 and the point count at the ground station's preview budget (6000).
import { useEffect, useRef, type MutableRefObject } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { Frame, MapPreview, Track, TrailPt } from '@/lib/telemetry';
import { interpolate, toEnu } from '@/lib/telemetry';
import { droneColor, droneInk, heightColor } from '@/lib/design';

type Props = {
  latest: MutableRefObject<Frame | null>;
  tracks: MutableRefObject<Map<number, Track>>;
  trails: MutableRefObject<Map<number, TrailPt[]>>;
  preview: MutableRefObject<MapPreview | null>;
  selected: number | null;
  follow: boolean;
  heightMaxM: number;
};

const BG = 0x1b1f24;

function labelTexture(text: string, bg: string, ink: string) {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d')!;
  g.beginPath(); g.arc(64, 64, 60, 0, Math.PI * 2); g.fillStyle = '#FFFFFF'; g.fill();
  g.beginPath(); g.arc(64, 64, 54, 0, Math.PI * 2); g.fillStyle = '#000000'; g.fill();
  g.beginPath(); g.arc(64, 64, 49, 0, Math.PI * 2); g.fillStyle = bg; g.fill();
  g.fillStyle = ink;
  g.font = '700 64px Inter, system-ui, sans-serif';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(text, 64, 68);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export default function Scene3D(p: Props) {
  const { latest, tracks, trails, preview, selected, follow, heightMaxM } = p;
  const host = useRef<HTMLDivElement>(null);
  const live = useRef({ selected, follow, heightMaxM });
  useEffect(() => { live.current = { selected, follow, heightMaxM }; }, [selected, follow, heightMaxM]);

  useEffect(() => {
    const el = host.current!;
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.setClearColor(BG);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(50, 1, 1, 5000);
    camera.position.set(150, 250, 250);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.maxPolarAngle = Math.PI * 0.49;
    scene.add(new THREE.AmbientLight(0xffffff, 1));

    const grid = new THREE.GridHelper(800, 40, 0x7d8896, 0x3b434d);
    scene.add(grid);
    const pointsGeo = new THREE.BufferGeometry();
    const pointsMat = new THREE.PointsMaterial({ size: 0.5, vertexColors: true, sizeAttenuation: true });
    const points = new THREE.Points(pointsGeo, pointsMat);
    scene.add(points);
    const areaLine = new THREE.LineLoop(new THREE.BufferGeometry(), new THREE.LineDashedMaterial({ color: 0xffffff, dashSize: 6, gapSize: 4 }));
    scene.add(areaLine);

    type DroneObj = { sprite: THREE.Sprite; stem: THREE.Line; trail: THREE.Line };
    const drones = new Map<number, DroneObj>();
    const getDrone = (id: number) => {
      let d = drones.get(id);
      if (d) return d;
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: labelTexture(String(id), droneColor(id), droneInk(id)),
        sizeAttenuation: false, depthTest: false }));
      sprite.renderOrder = 10;
      const stem = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: droneColor(id), transparent: true, opacity: 0.6 }));
      const trail = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: droneColor(id) }));
      scene.add(sprite, stem, trail);
      d = { sprite, stem, trail };
      drones.set(id, d);
      return d;
    };

    let lastPreviewT = -1;
    let ground = 0;
    let fitted = false;
    const target = new THREE.Vector3();
    let raf = 0;
    const w = window as unknown as Record<string, unknown>;
    let frames = 0, win = performance.now();

    const resize = () => {
      const W = el.clientWidth, H = el.clientHeight;
      renderer.setSize(W, H, false);
      renderer.domElement.style.width = '100%';
      renderer.domElement.style.height = '100%';
      camera.aspect = W / Math.max(1, H);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();

    const draw = (now: number) => {
      raf = requestAnimationFrame(draw);
      frames++;
      if (now - win > 1000) { w.__dash3dFps = Math.round((frames * 1000) / (now - win)); frames = 0; win = now; }
      const L = live.current;
      const mp = preview.current;
      const scale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--scale')) || 1;
      if (mp && mp.t !== lastPreviewT) {
        lastPreviewT = mp.t;
        const us = mp.points.map((q) => q[2]).sort((a, b) => a - b);
        ground = us.length ? us[Math.floor(us.length * 0.05)] : 0;
        const pos = new Float32Array(mp.points.length * 3), col = new Float32Array(mp.points.length * 3);
        const c = new THREE.Color();
        mp.points.forEach(([e, n, u], i) => {
          pos.set([e, u - ground, -n], i * 3);
          c.setStyle(heightColor(u - ground, L.heightMaxM), THREE.SRGBColorSpace);
          col.set([c.r, c.g, c.b], i * 3);
        });
        pointsGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        pointsGeo.setAttribute('color', new THREE.BufferAttribute(col, 3));
        pointsGeo.computeBoundingSphere();
        if (mp.area) {
          areaLine.geometry.setFromPoints(mp.area.map(([e, n]) => new THREE.Vector3(e, 0.2, -n)));
          areaLine.computeLineDistances();
          if (!fitted) {
            const ce = mp.area.reduce((s, q) => s + q[0], 0) / mp.area.length, cn = mp.area.reduce((s, q) => s + q[1], 0) / mp.area.length;
            grid.position.set(ce, 0, -cn);
            controls.target.set(ce, 0, -cn);
            camera.position.set(ce + 180, 260, -cn + 260);
            fitted = true;
          }
        }
        w.__dash3d = { points: mp.points.length };
      }
      pointsMat.size = (mp?.cell_m ?? 0.5) * scale;
      w.__dash3dSize = pointsMat.size;

      const f = latest.current;
      const ref = mp?.reference ?? (f?.drones.find((d) => d.lat != null) ? { lat: f!.drones.find((d) => d.lat != null)!.lat!, lon: f!.drones.find((d) => d.lat != null)!.lon!, alt: 0 } : null);
      let nd = 0;
      if (f && ref) {
        for (const d of f.drones) {
          const q = interpolate(tracks.current.get(d.id), now);
          if (!q) continue;
          const [e, n] = toEnu(ref, q.lat, q.lon);
          const h = mp && d.amsl_m != null ? d.amsl_m - ref.alt - ground : d.alt_m ?? 0;
          const o = getDrone(d.id);
          o.sprite.position.set(e, h, -n);
          o.sprite.scale.setScalar(0.045 * scale);
          o.stem.geometry.setFromPoints([new THREE.Vector3(e, h, -n), new THREE.Vector3(e, 0, -n)]);
          const tl = trails.current.get(d.id) ?? [];
          o.trail.geometry.setFromPoints(tl.map((t) => {
            const [te, tn] = toEnu(ref, t.lat, t.lon);
            return new THREE.Vector3(te, t.amsl != null ? t.amsl - ground : h, -tn);
          }));
          nd++;
          if (L.follow && d.id === L.selected) target.set(e, h, -n);
        }
        if (!fitted && !mp && nd) {
          const s = [...drones.values()][0].sprite.position;
          controls.target.copy(s);
          camera.position.set(s.x + 60, s.y + 60, s.z + 60);
          fitted = true;
        }
      }
      if (L.follow && drones.has(L.selected ?? -1)) {
        const delta = target.clone().sub(controls.target).multiplyScalar(0.1);
        controls.target.add(delta);
        camera.position.add(delta);
      }
      w.__dash3dDrones = nd;
      controls.update();
      renderer.render(scene, camera);
    };
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      scene.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose();
        const mat = m.material as THREE.Material & { map?: THREE.Texture };
        mat?.map?.dispose();
        mat?.dispose?.();
      });
      renderer.dispose();
      el.removeChild(renderer.domElement);
    };
  }, [latest, tracks, trails, preview]);

  return (
    <div ref={host} className="scene3d" aria-label="3D view of the swarm and the merged map">
      <div className="scene3d-note">3D view · drag to orbit, scroll to zoom · grid 20 m at ground level</div>
    </div>
  );
}
