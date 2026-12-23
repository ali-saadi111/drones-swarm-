import type { Metadata } from 'next';
// Self-hosted fonts (bundled from node_modules at build time; no font CDN).
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/inter/700.css';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import '@fontsource/ibm-plex-mono/600.css';
import './globals.css';

export const metadata: Metadata = { title: 'swarmsim · ground station' };

// Theme and scale are applied before first paint from localStorage, so there is no flash.
const boot = `try{var t=localStorage.getItem('dash.theme')||'dark';var s=parseFloat(localStorage.getItem('dash.scale')||'1');document.documentElement.dataset.theme=t;document.documentElement.style.setProperty('--scale',String(s>0?s:1));}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: boot }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
