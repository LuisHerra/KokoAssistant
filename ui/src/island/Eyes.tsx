import { useEffect, useRef } from 'react';
import { ClaudeMascot } from './ClaudeMascot';
import { useClaudeBusy } from './runtime';

export type EyesMood = 'idle' | 'listening' | 'thinking' | 'speaking' | 'happy' | 'error' | 'sleeping';

/** Color of the eyes for each state (customisable via `color`). */
const MOOD_COLOR: Record<EyesMood, string> = {
  idle: '#f4f4f5',
  listening: '#5DCAA5',
  thinking: '#AFA9EC',
  speaking: '#f4f4f5',
  happy: '#FAC775',
  error: '#F09595',
  sleeping: '#71717a',
};

/**
 * Koko's eyes: two vertical rounded rectangles.
 * Blink at random, wink now and then, follow the cursor and change color
 * with the state. Animated per frame by writing styles (no re-renders).
 */
export function Eyes({ mood = 'idle', size = 1, color, getLevel }: {
  mood?: EyesMood;
  size?: number;
  color?: string;
  /** Level 0..1: when speaking/listening the eyes "pulse" with the sound. */
  getLevel?: () => number;
}) {
  // While Claude Code is working, its mascot replaces the eyes
  const claudeBusy = useClaudeBusy();
  const left = useRef<HTMLSpanElement>(null);
  const right = useRef<HTMLSpanElement>(null);
  const wrap = useRef<HTMLSpanElement>(null);
  const moodRef = useRef(mood);
  moodRef.current = mood;
  const levelRef = useRef(getLevel);
  levelRef.current = getLevel;

  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    let raf = 0;
    let now0 = performance.now();
    let nextBlink = now0 + 1200 + Math.random() * 2500;
    let blink: { until: number; which: 'both' | 'left' | 'right' } | null = null;
    let lookX = 0, lookY = 0, curX = 0, curY = 0, env = 0;
    let lastMove = 0;
    const onMove = (e: PointerEvent) => {
      const r = wrap.current?.getBoundingClientRect();
      if (!r) return;
      lookX = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / 160));
      lookY = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / 120));
      lastMove = performance.now();
    };
    window.addEventListener('pointermove', onMove, { passive: true });

    const frame = (now: number) => {
      const m = moodRef.current;
      const lv = Math.max(0, Math.min(1, levelRef.current?.() ?? 0));
      env += (lv - env) * 0.25;

      // blinks and winks (the wink is ~1 in 5)
      if (!reduce && m !== 'sleeping' && now > nextBlink && !blink) {
        const wink = Math.random() < 0.2;
        blink = { until: now + (wink ? 380 : 140), which: wink ? (Math.random() < 0.5 ? 'left' : 'right') : 'both' };
        nextBlink = now + 2200 + Math.random() * 3800;
      }
      if (blink && now > blink.until) blink = null;

      // where it looks: cursor if it moved recently; otherwise its own gaze per state
      const idleLook = now - lastMove > 3500;
      let tx = idleLook ? Math.sin(now / 2300) * 0.35 : lookX;
      let ty = idleLook ? 0 : lookY;
      if (m === 'thinking') { tx = Math.sin(now / 700) * 0.6; ty = -0.8; }
      if (m === 'error') { tx = Math.sin(now / 60) * 0.25; }
      curX += (tx - curX) * 0.12;
      curY += (ty - curY) * 0.12;

      let open = 1; // eye opening 0..1
      if (m === 'sleeping') open = 0.12 + Math.sin(now / 900) * 0.04;
      if (m === 'happy') open = 0.45; // squinting "smile"
      const pulse = m === 'speaking' || m === 'listening' ? 1 + env * 0.25 : 1;

      const apply = (el: HTMLSpanElement | null, side: 'left' | 'right') => {
        if (!el) return;
        const closed = blink && (blink.which === 'both' || blink.which === side);
        const sy = (closed ? 0.1 : open) * pulse;
        el.style.transform = `translate(${(curX * 3).toFixed(2)}px, ${(curY * 2.5).toFixed(2)}px) scaleY(${sy.toFixed(3)})`;
      };
      apply(left.current, 'left');
      apply(right.current, 'right');
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('pointermove', onMove);
    };
  }, []);

  if (claudeBusy) return <ClaudeMascot size={Math.max(0.8, size)} />;
  const c = color ?? MOOD_COLOR[mood];
  return (
    <span ref={wrap} className="eyes" style={{ ['--eye-c' as string]: c, ['--eye-s' as string]: size }} aria-hidden="true">
      <span ref={left} className="eye" />
      <span ref={right} className="eye" />
    </span>
  );
}
