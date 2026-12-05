import { useEffect, useRef, useState } from 'react';
import { lerpOklch, oklchToHex, rgbToOklch, type Oklch } from './albumColor';

/**
 * Aurora palettes inspired by real auroras. In 'auto' mode the base (blue +
 * green) is the most frequent; the others show up now and then and red is rare.
 * The user can pin a preset or pick their own color (Settings → General).
 */
export const SCENES: Array<{ name: string; label: string; weight: number; stops: [string, string, string] }> = [
  { name: 'boreal', label: 'Boreal', weight: 0.5, stops: ['#1e6bff', '#2bd67b', '#0fb5a8'] },
  { name: 'glaciar', label: 'Glaciar', weight: 0.2, stops: ['#22d3ee', '#3b82f6', '#34d399'] },
  { name: 'violeta', label: 'Violeta', weight: 0.15, stops: ['#7c3aed', '#22c55e', '#3b82f6'] },
  { name: 'magenta', label: 'Magenta', weight: 0.1, stops: ['#d946ef', '#6366f1', '#10b981'] },
  { name: 'rojo', label: 'Roja', weight: 0.05, stops: ['#ef4444', '#a855f7', '#22c55e'] },
];

const HOLD_MS = 12000; // time on each palette (auto mode)
const FADE_MS = 4000; // transition between palettes

export const hexToOklch = (hex: string): Oklch => {
  const n = parseInt(hex.replace('#', '').padEnd(6, '0').slice(0, 6), 16);
  return rgbToOklch((n >> 16) & 255, (n >> 8) & 255, n & 255);
};
const SCENE_OKLCH = SCENES.map((s) => s.stops.map(hexToOklch));

/** 3 harmonious stops from a single color (custom mode). */
export function stopsFromColor(hex: string): Oklch[] {
  const c = hexToOklch(hex);
  const base = { l: Math.min(0.78, Math.max(0.5, c.l)), c: Math.max(0.12, c.c), h: c.h };
  return [
    { ...base, h: (base.h + 340) % 360, l: base.l - 0.08 },
    base,
    { ...base, h: (base.h + 28) % 360, c: base.c * 0.85 },
  ];
}

function pickNext(current: number): number {
  if (current !== 0 && Math.random() < 0.6) return 0;
  let r = Math.random() * SCENES.reduce((a, s, i) => a + (i === current ? 0 : s.weight), 0);
  for (let i = 0; i < SCENES.length; i++) {
    if (i === current) continue;
    r -= SCENES[i].weight;
    if (r <= 0) return i;
  }
  return 0;
}

/**
 * Returns the aurora's 3 colors.
 * mode: 'auto' (changes on its own) | scene name | 'custom' (uses customHex).
 */
export function useAuroraPalette(paused = false, mode = 'auto', customHex = '#2bd67b'): string[] {
  const [stops, setStops] = useState<string[]>(SCENES[0].stops);
  const cur = useRef<Oklch[]>(SCENE_OKLCH[0]);
  const scene = useRef(0);

  useEffect(() => {
    if (paused) return;
    let raf = 0;
    let timer = 0;
    const fadeTo = (to: Oklch[], ms: number, then?: () => void) => {
      cancelAnimationFrame(raf);
      const from = cur.current;
      const t0 = performance.now();
      const step = (now: number) => {
        const k = Math.min(1, (now - t0) / ms);
        const e = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
        cur.current = from.map((c, i) => lerpOklch(c, to[i], e));
        setStops(cur.current.map(oklchToHex));
        if (k < 1) raf = requestAnimationFrame(step);
        else then?.();
      };
      raf = requestAnimationFrame(step);
    };

    if (mode === 'custom') {
      fadeTo(stopsFromColor(customHex), 700);
    } else if (mode !== 'auto') {
      const idx = Math.max(0, SCENES.findIndex((s) => s.name === mode));
      scene.current = idx;
      fadeTo(SCENE_OKLCH[idx], 900);
    } else {
      const cycle = (idx: number) => {
        fadeTo(SCENE_OKLCH[idx], FADE_MS, () => {
          scene.current = idx;
          timer = window.setTimeout(() => cycle(pickNext(idx)), HOLD_MS);
        });
      };
      timer = window.setTimeout(() => cycle(pickNext(scene.current)), HOLD_MS);
    }
    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(timer);
    };
  }, [paused, mode, customHex]);

  return stops;
}
