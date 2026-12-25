import type { Metadata } from 'next';
// Self-hosted fonts (bundled from node_modules at build time; no font CDN).
import '@fontsource-variable/archivo/wdth.css';
import '@fontsource-variable/archivo/wdth-italic.css';
import './globals.css';

export const metadata: Metadata = { title: 'swarmsim · ground station' };

// The scale is applied before first paint from localStorage, so there is no flash.
const boot = `try{var s=parseFloat(localStorage.getItem('dash.scale')||'1');document.documentElement.style.setProperty('--scale',String(s>0?s:1));}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: boot }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
