import { useEffect, useRef, useState } from 'react';
import { KokoApiService, type PendingConfirmation } from '../services/kokoApi';
import { getSpeakLevel } from './runtime';

export interface Track {
  title: string;
  artist: string;
  source: string; // "KokoMusic", "Spotify"…
  cover: string; // URL o data URL
  duration: number; // s
  position: number; // s
}

export type IslandState =
  | { kind: 'idle' }
  | { kind: 'compose'; draft?: string; listen?: boolean }
  | { kind: 'listening'; mode: 'command' | 'dictate'; partial?: string }
  | { kind: 'thinking'; steps: string[]; working: boolean; title?: string; background?: boolean }
  | { kind: 'answer'; text: string; query?: string; youtube?: { embedUrl: string; title: string } }
  | { kind: 'panel'; tab: import('./panel').PanelTab }
  | { kind: 'map'; map: import('./MapView').MapData; text?: string; query?: string }
  | { kind: 'music'; track: Track; playing: boolean }
  | { kind: 'done'; label: string; status?: 'running' | 'done' | 'failed' }
  | { kind: 'danger'; title: string; detail: string; confirmLabel?: string; /** id from the daemon (confirm_action) */ confirmationId?: string }
  | { kind: 'quick' }
  | { kind: 'sleep' };

export type IslandKind = IslandState['kind'];

/** Tamaño del cuerpo de la isla (sin hombros) por estado. */
export function sizeFor(s: IslandState): { w: number; h: number } {
  switch (s.kind) {
    case 'idle':
      return { w: 148, h: 36 };
    case 'compose':
      return { w: 480, h: 94 };
    case 'listening':
      return s.partial ? { w: 400, h: 76 } : { w: 300, h: 48 };
    case 'thinking':
      if (s.background) return { w: 500, h: s.working ? 58 + Math.min(4, s.steps.length) * 21 : 52 };
      return s.working ? { w: 340, h: 50 + Math.min(3, s.steps.length) * 20 } : { w: 300, h: 48 };
    case 'answer':
      if (s.youtube) return { w: 520, h: 400 };
      {
        // height by estimated content: ~64 characters per line, extra for code blocks and lists
        const lines = s.text.split('\n').reduce((a, l) => a + Math.max(1, Math.ceil(l.length / 64)), 0);
        const code = (s.text.match(/```/g)?.length ?? 0) / 2;
        return { w: 520, h: Math.min(380, Math.max(132, 92 + lines * 20 + code * 16)) };
      }
    case 'map':
      return { w: 560, h: 400 };
    case 'panel':
      return { w: 620, h: 460 };
    case 'music':
      return { w: 392, h: 136 };
    case 'done':
      return { w: 270, h: 44 };
    case 'danger':
      return { w: 410, h: 130 };
    case 'quick':
      return { w: 410, h: 214 };
    case 'sleep':
      return { w: 66, h: 26 };
  }
}

// ---------------------------------------------------------------------------
// Nivel de audio. Por ahora simulado; en la fase 1 llegará del daemon por WS
// (evento `audio.level`) o del evento Tauri `island:level`.
// ---------------------------------------------------------------------------
const SYL = [[0.1, 0.16, 0.9], [0.3, 0.12, 0.7], [0.5, 0.2, 1], [0.95, 0.14, 0.8], [1.3, 0.22, 0.95], [1.9, 0.16, 0.85], [2.3, 0.18, 0.9], [3.05, 0.24, 1], [3.6, 0.16, 0.9]];
let externalLevel: number | null = null;
export function getAudioLevel(): number {
  const spk = getSpeakLevel();
  if (spk > 0) return spk;
  if (externalLevel !== null) return externalLevel;
  const u = (performance.now() / 1000) % 4.2;
  let a = 0.05;
  for (const [s, d, p] of SYL) {
    const x = (u - s) / d;
    if (x >= 0 && x <= 1) a = Math.max(a, p * 0.5 * (1 - Math.cos(2 * Math.PI * x)));
  }
  return a;
}

// ---------------------------------------------------------------------------
// Portadas de demo generadas en canvas (sin red, sin CORS).
// ---------------------------------------------------------------------------
function makeCover(c: [string, string, string]): string {
  const cv = document.createElement('canvas');
  cv.width = cv.height = 96;
  const x = cv.getContext('2d')!;
  x.fillStyle = c[0];
  x.fillRect(0, 0, 96, 96);
  x.fillStyle = c[1];
  x.beginPath();
  x.arc(60, 40, 30, 0, Math.PI * 2);
  x.fill();
  x.fillStyle = c[2];
  x.fillRect(0, 68, 96, 28);
  return cv.toDataURL();
}

export function demoTracks(): Track[] {
  return [
    { title: 'Midnight City', artist: 'M83', c: ['#1a1240', '#D4537E', '#f0997b'] as [string, string, string], d: 243 },
    { title: 'Blinding Lights', artist: 'The Weeknd', c: ['#2a0505', '#E24B4A', '#111111'] as [string, string, string], d: 200 },
    { title: 'Ocean Eyes', artist: 'Billie Eilish', c: ['#0a2a3a', '#5DCAA5', '#9FE1CB'] as [string, string, string], d: 200 },
    { title: 'Gris de domingo', artist: 'Lo-fi Koko', c: ['#555555', '#777777', '#999999'] as [string, string, string], d: 180 },
    { title: 'Sunflower', artist: 'Post Malone', c: ['#3a2a00', '#EF9F27', '#FAC775'] as [string, string, string], d: 158 },
  ].map((t) => ({ title: t.title, artist: t.artist, source: 'KokoMusic', cover: makeCover(t.c), duration: t.d, position: 64 }));
}

// ---------------------------------------------------------------------------
// Puente con Tauri: el daemon / la ventana principal emiten `island:state`
// e `island:level`. Si no estamos en Tauri, no hace nada.
// ---------------------------------------------------------------------------
export const inTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

export function useIslandBridge(setState: (s: IslandState) => void, onDemoNext: () => void, onCompose?: (listen?: boolean) => void) {
  const composeRef = useRef(onCompose);
  composeRef.current = onCompose;
  const setRef = useRef(setState);
  setRef.current = setState;
  const demoRef = useRef(onDemoNext);
  demoRef.current = onDemoNext;
  useEffect(() => {
    if (!inTauri) return;
    const offs: Array<() => void> = [];
    let alive = true;
    import('@tauri-apps/api/event').then(({ listen }) => {
      if (!alive) return;
      listen<IslandState>('island:state', (e) => setRef.current(e.payload)).then((u) => offs.push(u));
      listen<number>('island:level', (e) => {
        externalLevel = e.payload;
      }).then((u) => offs.push(u));
      listen('island:demo-next', () => demoRef.current()).then((u) => offs.push(u));
      listen('island:compose', () => composeRef.current?.(false)).then((u) => offs.push(u));
      listen('island:dictate', () => composeRef.current?.(true)).then((u) => offs.push(u));
    });
    return () => {
      alive = false;
      offs.forEach((u) => u());
    };
  }, []);
}

/** Informa a Rust del rectángulo "clicable" (px lógicos, relativos a la ventana). */
export async function reportHitRect(x: number, y: number, w: number, h: number) {
  if (!inTauri) return;
  const { invoke } = await import('@tauri-apps/api/core');
  invoke('island_set_hit_rect', { x, y, w, h }).catch(() => {});
}

// ---------------------------------------------------------------------------
// Guion de demo
// ---------------------------------------------------------------------------
export function useDemo() {
  const tracks = useState(demoTracks)[0];
  const [state, setState] = useState<IslandState>({ kind: 'idle' });
  const [trackIdx, setTrackIdx] = useState(0);
  return { tracks, state, setState, trackIdx, setTrackIdx };
}

// ---------------------------------------------------------------------------
// Confirming dangerous actions: the main window sends them to the island.
// Outside Tauri (plain browser) we fall back to window.confirm.
// ---------------------------------------------------------------------------
export async function showConfirmationInIsland(c: PendingConfirmation) {
  const state: IslandState = {
    kind: 'danger',
    title: c.title,
    detail: c.detail,
    confirmLabel: c.confirm_label,
    confirmationId: c.id,
  };
  if (inTauri) {
    const { emitTo } = await import('@tauri-apps/api/event');
    await emitTo('island', 'island:state', state);
    return;
  }
  const ok = window.confirm(`\n\n`);
  await KokoApiService.confirmAction(c.id, ok);
}