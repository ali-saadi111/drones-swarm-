// Colour roles that are data, not theme chrome (theme tokens live in globals.css).

// Six-colour drone palette: Okabe-Ito hues (distinguishable with the common colour-vision
// deficiencies), without vermillion so no drone reads as the "critical" red. Every use draws a
// dark + light double outline, so a marker holds on dark, light, satellite and 3D backgrounds.
export const DRONE_COLORS = ['#E69F00', '#56B4E9', '#009E73', '#F0E442', '#0072B2', '#CC79A7'] as const;
// Text drawn on top of each palette colour (whichever of black / white contrasts more).
export const DRONE_INK = ['#000000', '#000000', '#000000', '#000000', '#FFFFFF', '#000000'] as const;

export function droneColor(id: number) {
  return DRONE_COLORS[(id - 1) % DRONE_COLORS.length];
}
export function droneInk(id: number) {
  return DRONE_INK[(id - 1) % DRONE_INK.length];
}

// Perceptual height ramp (single blue hue, lightness rising evenly from mid blue to near white).
// It shares no hue with the status colours (green / amber / red).
// The low end starts at a mid blue, so a low drone's bar is still visible on the dark theme.
export const HEIGHT_STOPS = ['#2B5C9E', '#3474B4', '#3F8CC6', '#5AA5D4', '#7FBDE0', '#AAD5EC', '#DCEFF8'];
export const HEIGHT_MAX_M = 30;      // default; the map and cards pass the mission height range
// Legend top: a round number above the highest transit layer (survey 50 m + 5 x 8 m = 90 m -> 100 m).
export function heightMax(missionAlt?: number | null, drones = 6, step = 8) {
  if (!missionAlt) return HEIGHT_MAX_M;
  return Math.max(HEIGHT_MAX_M, Math.ceil((missionAlt + step * (drones - 1) + 5) / 10) * 10);
}

function hexToRgb(h: string) {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export function heightColor(altM: number | null | undefined, maxM = HEIGHT_MAX_M) {
  if (altM == null || !Number.isFinite(altM)) return HEIGHT_STOPS[0];
  const t = Math.min(1, Math.max(0, altM / maxM)) * (HEIGHT_STOPS.length - 1);
  const i = Math.min(HEIGHT_STOPS.length - 2, Math.floor(t));
  const f = t - i;
  const a = hexToRgb(HEIGHT_STOPS[i]);
  const b = hexToRgb(HEIGHT_STOPS[i + 1]);
  const c = a.map((v, j) => Math.round(v + (b[j] - v) * f));
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
}

// Stale data: full strength for the first second, then fading to 45 % by ~10 s.
export function staleOpacity(ageS: number | null) {
  if (ageS == null) return 0.45;
  if (ageS <= 1) return 1;
  return Math.max(0.45, 1 - (ageS - 1) * 0.06);
}
