// Top-down quadcopter icon (X frame: four rotors, arms, body with a nose), used for the brand mark
// and the cards. lib/quad.ts draws the same shape for the 2D map and the 3D view.
const ROTORS = [[-11, -11], [11, -11], [11, 11], [-11, 11]];

export default function DroneIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="-20 -20 40 40" className={className} aria-hidden="true">
      <path d="M-11 -11 11 11M11 -11 -11 11" stroke="currentColor" strokeWidth="3.6" strokeLinecap="round" />
      {ROTORS.map(([x, y]) => <circle key={`${x},${y}`} cx={x} cy={y} r="7" fill="none" stroke="currentColor" strokeWidth="2.6" />)}
      <path d="M0 -10 6 -5V7H-6V-5Z" fill="currentColor" />
    </svg>
  );
}
