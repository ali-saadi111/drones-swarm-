// Canvas drawing shared by the 2D map (markers) and the 3D view (sprites).
export function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

// Top-down quadcopter marker (the same shape as components/DroneIcon): X arms, four rotor
// rings, a body square with the drone number; rotated to the heading, with a
// short nose tick so the heading reads at a glance. Dark casing under everything.
export function drawQuad(ctx: CanvasRenderingContext2D, x: number, y: number, s: number, hdg: number | null, color: string,
  ink: string, label: string, px: number) {
  const a = ((hdg ?? 0) * Math.PI) / 180;
  const arm = s * 0.62, rr = s * 0.42, b = s * 0.42;
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(a);
  const rot = [[-arm, -arm], [arm, -arm], [arm, arm], [-arm, arm]];
  for (const [w, c] of [[s * 0.34, 'rgba(0,0,0,0.9)'], [s * 0.17, color]] as const) {
    ctx.strokeStyle = c; ctx.lineWidth = w; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(-arm, -arm); ctx.lineTo(arm, arm); ctx.moveTo(arm, -arm); ctx.lineTo(-arm, arm); ctx.stroke();
  }
  for (const [rx, ry] of rot) {
    ctx.beginPath(); ctx.arc(rx, ry, rr, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(0,0,0,0.55)'; ctx.fill();
    ctx.lineWidth = s * 0.2; ctx.strokeStyle = 'rgba(0,0,0,0.9)'; ctx.stroke();
    ctx.lineWidth = s * 0.1; ctx.strokeStyle = color; ctx.stroke();
  }
  // nose tick
  ctx.beginPath(); ctx.moveTo(-b * 0.55, -b - s * 0.05); ctx.lineTo(0, -b - s * 0.42); ctx.lineTo(b * 0.55, -b - s * 0.05); ctx.closePath();
  ctx.fillStyle = '#ffffff'; ctx.fill(); ctx.lineWidth = s * 0.06; ctx.strokeStyle = '#000'; ctx.stroke();
  roundRect(ctx, -b - s * 0.08, -b - s * 0.08, (b + s * 0.08) * 2, (b + s * 0.08) * 2, s * 0.22);
  ctx.fillStyle = '#000'; ctx.fill();
  roundRect(ctx, -b, -b, b * 2, b * 2, s * 0.16);
  ctx.fillStyle = color; ctx.fill();
  ctx.rotate(-a);
  ctx.fillStyle = ink;
  ctx.font = `800 ${px}px 'Archivo Variable', Arial, sans-serif`;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(label, 0, px * 0.05);
  ctx.restore();
}
