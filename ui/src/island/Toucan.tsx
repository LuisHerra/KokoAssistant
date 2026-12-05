import { useEffect, useRef } from 'react';

export type ToucanMood =
  | 'idle'
  | 'wake'
  | 'listening'
  | 'dictating'
  | 'thinking'
  | 'speaking'
  | 'done'
  | 'error'
  | 'danger'
  | 'sleeping'
  | 'music';

interface Props {
  mood: ToucanMood;
  size?: number;
  /** Level 0..1 (Koko's voice or the microphone): opens the beak and moves the body. */
  getLevel?: () => number;
  headphones?: boolean;
}

/**
 * Koko the toucan, with a procedural rig.
 *
 * Every part (body, head, beak, wing, tail, eyes, eyelids, feet) is a group
 * with its own transform. Each frame the target pose for the current mood
 * (+ time, audio level and cursor) is computed and the current pose follows it
 * with damping, so moods blend smoothly into each other.
 */

type Pose = {
  bodyY: number; // vertical offset of the whole bird
  squash: number; // body scaleY (breathing / jumps)
  lean: number; // body tilt (deg)
  headRot: number; // head tilt (deg)
  headY: number;
  beak: number; // jaw opening (deg)
  wing: number; // wing rotation (deg, negative = raise)
  tail: number; // tail (deg)
  lookX: number; // pupil -1..1
  lookY: number;
  lid: number; // 0 open, 1 closed
  foot: number; // foot tap
};

const ZERO: Pose = { bodyY: 0, squash: 1, lean: 0, headRot: 0, headY: 0, beak: 0, wing: 0, tail: 0, lookX: 0, lookY: 0, lid: 0, foot: 0 };

const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));

/** Shared cursor position (normalised to the window). */
const cursor = { x: 0.5, y: 0.2, moved: 0 };
if (typeof window !== 'undefined') {
  window.addEventListener('pointermove', (e) => {
    cursor.x = e.clientX / window.innerWidth;
    cursor.y = e.clientY / window.innerHeight;
    cursor.moved = performance.now();
  }, { passive: true });
}

/** Toucan hidden for now: switch to true to bring it back. */
export const SHOW_TOUCAN = false;

export function Toucan(props: Props) {
  return SHOW_TOUCAN ? <ToucanRig {...props} /> : null;
}

function ToucanRig({ mood, size = 38, getLevel, headphones }: Props) {
  const r = {
    root: useRef<SVGGElement>(null),
    body: useRef<SVGGElement>(null),
    head: useRef<SVGGElement>(null),
    jaw: useRef<SVGGElement>(null),
    wing: useRef<SVGGElement>(null),
    tail: useRef<SVGGElement>(null),
    pupil: useRef<SVGCircleElement>(null),
    shine: useRef<SVGCircleElement>(null),
    lid: useRef<SVGPathElement>(null),
    footL: useRef<SVGPathElement>(null),
    zz: useRef<SVGGElement>(null),
    dots: useRef<SVGGElement>(null),
  };
  const moodRef = useRef(mood);
  const moodSince = useRef(performance.now());
  if (moodRef.current !== mood) {
    moodRef.current = mood;
    moodSince.current = performance.now();
  }
  const levelRef = useRef(getLevel);
  levelRef.current = getLevel;

  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const cur: Pose = { ...ZERO };
    let raf = 0;
    let last = performance.now();
    let env = 0; // audio envelope
    let nextBlink = last + 1500 + Math.random() * 2500;
    let blinkUntil = 0;
    // idle "fidgets": preen, look around, tail flick
    let fidget: { kind: 'preen' | 'look' | 'flick'; until: number; dir: number } | null = null;
    let nextFidget = last + 4000 + Math.random() * 5000;

    const frame = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const t = now / 1000;
      const m = moodRef.current;
      const since = (now - moodSince.current) / 1000;
      const lvRaw = clamp(levelRef.current?.() ?? 0, 0, 1);
      env += (lvRaw - env) * (lvRaw > env ? 0.5 : 0.18);

      // ---- base pose: breathing + cursor
      const tp: Pose = { ...ZERO };
      tp.squash = 1 + Math.sin(t * 2.2) * 0.018;
      tp.bodyY = Math.sin(t * 2.2) * 0.25;
      const recent = now - cursor.moved < 4000;
      const lx = recent ? (cursor.x - 0.5) * 2 : 0.35;
      const ly = recent ? (cursor.y - 0.15) * 2 : 0;
      tp.lookX = clamp(lx, -1, 1);
      tp.lookY = clamp(ly, -1, 1);
      tp.headRot = tp.lookX * 4 - tp.lookY * 3;

      // ---- per mood
      switch (m) {
        case 'idle':
          if (!reduce && now > nextFidget && !fidget) {
            const kinds = ['preen', 'look', 'flick'] as const;
            fidget = { kind: kinds[Math.floor(Math.random() * 3)], until: now + 1400, dir: Math.random() < 0.5 ? -1 : 1 };
            nextFidget = now + 6000 + Math.random() * 7000;
          }
          if (fidget) {
            const p = 1 - (fidget.until - now) / 1400; // 0..1
            const bell = Math.sin(clamp(p, 0, 1) * Math.PI);
            if (fidget.kind === 'preen') { tp.headRot = 28 * bell; tp.headY = 2.5 * bell; tp.wing = -12 * bell; tp.lookY = 1; }
            if (fidget.kind === 'look') { tp.lookX = fidget.dir * (p < 0.5 ? 1 : -1); tp.headRot = fidget.dir * (p < 0.5 ? 8 : -8); }
            if (fidget.kind === 'flick') { tp.tail = Math.sin(p * Math.PI * 6) * 14 * bell; }
            if (now > fidget.until) fidget = null;
          }
          break;
        case 'wake':
          tp.bodyY = -3 * Math.exp(-since * 6) * Math.abs(Math.sin(since * 12));
          tp.wing = -20 * Math.exp(-since * 5);
          tp.lookX = 0.6; tp.lookY = -0.2;
          break;
        case 'listening':
          tp.headRot = -12 + Math.sin(t * 1.3) * 2;
          tp.lean = -4;
          tp.beak = 3 + env * 6;
          tp.lookX = 0.8; tp.lookY = 0;
          tp.squash = 1 + env * 0.05;
          break;
        case 'dictating':
          tp.headRot = 10; tp.headY = 1;
          tp.lookX = 0.7; tp.lookY = 0.9;
          tp.beak = env * 4;
          break;
        case 'thinking':
          tp.headRot = -8 + Math.sin(t * 1.6) * 6;
          tp.lookX = Math.sin(t * 1.1) * 0.6; tp.lookY = -1;
          tp.tail = Math.sin(t * 3) * 4;
          break;
        case 'speaking':
          tp.beak = 3 + env * 26;
          tp.headRot = Math.sin(t * 2.4) * 3 - env * 4;
          tp.bodyY += -env * 0.8;
          tp.wing = -env * 8;
          tp.lookX = 0.7; tp.lookY = 0.1;
          break;
        case 'music': {
          const beat = (t * 2.0) % 1; // ~120 bpm
          const hit = Math.exp(-beat * 7);
          tp.headY = hit * 2;
          tp.headRot = -6 * hit + Math.sin(t * Math.PI * 2) * 4;
          tp.bodyY += hit * 0.8;
          tp.tail = Math.sin(t * Math.PI * 2) * 8;
          tp.foot = hit;
          tp.lid = 0.45; // relaxed eyes, enjoying it
          break;
        }
        case 'done': {
          const hop = Math.max(0, Math.sin(Math.min(since, 0.5) * Math.PI * 2)) * Math.exp(-since * 2);
          tp.bodyY = -4 * hop;
          tp.wing = -35 * Math.exp(-since * 3) * Math.abs(Math.sin(since * 14));
          tp.tail = 10 * hop;
          tp.lookX = 0.6;
          tp.lid = since > 0.35 && since < 0.75 ? 1 : 0; // wink
          break;
        }
        case 'error':
          tp.headRot = -18 + Math.sin(since * 20) * 6 * Math.exp(-since * 3);
          tp.lookX = -0.4; tp.lookY = 0.4;
          tp.squash = 0.97;
          break;
        case 'danger':
          tp.squash = 1.06; tp.bodyY = -1;
          tp.headRot = 0; tp.lean = 2;
          tp.lookX = 0.9; tp.lookY = 0;
          tp.wing = -4;
          break;
        case 'sleeping':
          tp.headRot = 34; tp.headY = 3.5;
          tp.squash = 1 + Math.sin(t * 1.1) * 0.035;
          tp.lid = 1; tp.lookX = 0; tp.lookY = 0;
          break;
      }

      // ---- blink (except when sleeping)
      if (m !== 'sleeping') {
        if (now > nextBlink) { blinkUntil = now + 120; nextBlink = now + 2200 + Math.random() * 4000; }
        if (now < blinkUntil) tp.lid = 1;
      }

      // ---- damping toward the target (beak and eyelid faster)
      const follow = (k: keyof Pose, speed: number) => { cur[k] += (tp[k] - cur[k]) * (1 - Math.exp(-speed * dt)); };
      if (reduce) Object.assign(cur, tp);
      else {
        (['bodyY', 'squash', 'lean', 'headRot', 'headY', 'wing', 'tail', 'lookX', 'lookY', 'foot'] as const).forEach((k) => follow(k, 12));
        follow('beak', 30);
        follow('lid', 40);
      }

      // ---- apply
      r.body.current?.setAttribute('transform', `translate(0 ${cur.bodyY.toFixed(2)}) rotate(${cur.lean.toFixed(2)} 18 34) translate(18 34) scale(${(2 - cur.squash).toFixed(3)} ${cur.squash.toFixed(3)}) translate(-18 -34)`);
      r.head.current?.setAttribute('transform', `translate(0 ${cur.headY.toFixed(2)}) rotate(${cur.headRot.toFixed(2)} 19 17)`);
      r.jaw.current?.setAttribute('transform', `rotate(${cur.beak.toFixed(2)} 25 17.5)`);
      r.wing.current?.setAttribute('transform', `rotate(${cur.wing.toFixed(2)} 15 21)`);
      r.tail.current?.setAttribute('transform', `rotate(${cur.tail.toFixed(2)} 10 30)`);
      const px = 20.5 + cur.lookX * 0.9;
      const py = 14 + cur.lookY * 0.8;
      r.pupil.current?.setAttribute('cx', px.toFixed(2));
      r.pupil.current?.setAttribute('cy', py.toFixed(2));
      r.shine.current?.setAttribute('cx', (px - 0.6).toFixed(2));
      r.shine.current?.setAttribute('cy', (py - 0.6).toFixed(2));
      r.lid.current?.setAttribute('transform', `translate(0 ${(-3.4 + cur.lid * 3.4).toFixed(2)})`);
      r.lid.current?.setAttribute('opacity', cur.lid > 0.05 ? '1' : '0');
      r.footL.current?.setAttribute('transform', `rotate(${(-cur.foot * 18).toFixed(2)} 17 37)`);
      if (r.zz.current) r.zz.current.style.opacity = m === 'sleeping' ? '1' : '0';
      if (r.dots.current) r.dots.current.style.opacity = m === 'thinking' ? '1' : '0';

      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    // pause when the island is hidden (saves CPU)
    const onVis = () => {
      if (document.hidden) cancelAnimationFrame(raf);
      else { last = performance.now(); raf = requestAnimationFrame(frame); }
    };
    document.addEventListener('visibilitychange', onVis);
    return () => { cancelAnimationFrame(raf); document.removeEventListener('visibilitychange', onVis); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <svg className="toucan" data-mood={mood} width={size} height={size * (40 / 48)} viewBox="0 0 48 40" role="img" aria-label={`Koko (${mood})`}>
      <defs>
        <linearGradient id="tc-beak-g" x1="0" y1="0" x2="1" y2="0.3">
          <stop offset="0" stopColor="#7BC86C" />
          <stop offset="0.35" stopColor="#F6C84B" />
          <stop offset="0.75" stopColor="#F08A2C" />
          <stop offset="1" stopColor="#E24B4A" />
        </linearGradient>
        <radialGradient id="tc-body-g" cx="0.4" cy="0.35" r="0.7">
          <stop offset="0" stopColor="#2a2833" />
          <stop offset="1" stopColor="#121117" />
        </radialGradient>
      </defs>
      <g ref={r.root}>
        {/* feet (outside the body: they stay "perched") */}
        <path d="M20 36.5 v2.2 M21.6 36.5 v2.2" stroke="#5DCAA5" strokeWidth="1.1" strokeLinecap="round" />
        <path ref={r.footL} d="M16.4 36.6 v2.1" stroke="#5DCAA5" strokeWidth="1.1" strokeLinecap="round" />
        <g ref={r.body}>
          <g ref={r.tail}>
            <path d="M11 28 L3 37 L7.5 37.5 L13 31 Z" fill="#141319" stroke="rgba(255,255,255,0.25)" strokeWidth="0.5" />
          </g>
          <ellipse cx="17.5" cy="26" rx="9" ry="11" fill="url(#tc-body-g)" stroke="rgba(255,255,255,0.3)" strokeWidth="0.6" />
          {/* white bib and the red undertail feathers, both characteristic */}
          <path d="M20 17 Q27.5 20 25 28 Q22 32 19 29 Q16.5 24 20 17 Z" fill="#f4f1e8" />
          <path d="M14 34.5 Q17.5 36.8 21 34.6 Q17.5 35.2 14 34.5 Z" fill="#E24B4A" />
          <g ref={r.wing}>
            <path d="M11 20 Q8.5 28 12.5 34 Q16 31.5 16.5 24 Q15 20 11 20 Z" fill="#1d1c24" stroke="rgba(255,255,255,0.18)" strokeWidth="0.5" />
          </g>
          <g ref={r.head}>
            <circle cx="19" cy="15" r="7.2" fill="url(#tc-body-g)" stroke="rgba(255,255,255,0.3)" strokeWidth="0.6" />
            <path d="M18 13 Q22 9 26 13 Q25.5 18 22 19 Q18.5 18 18 13 Z" fill="#f4f1e8" opacity="0.95" />
            {/* eye with the blue ring */}
            <circle cx="20.5" cy="14" r="2.6" fill="#3B8FE0" />
            <circle ref={r.pupil} cx="20.5" cy="14" r="1.25" fill="#0b0b0b" />
            <circle ref={r.shine} cx="19.9" cy="13.4" r="0.45" fill="#fff" />
            <path ref={r.lid} d="M17.7 12.2 Q20.5 10.6 23.3 12.2 L23.3 14.2 Q20.5 15.4 17.7 14.2 Z" fill="#1b1a21" opacity="0" />
            {/* beak: big, upper + jaw */}
            <path d="M24.5 12.2 Q37 8.5 46.5 15.4 Q45.6 17.4 43 17.2 L25 17.6 Z" fill="url(#tc-beak-g)" />
            <path d="M28 13.4 Q36 11.2 44 15" stroke="rgba(0,0,0,0.18)" strokeWidth="0.5" fill="none" />
            <g ref={r.jaw}>
              <path d="M25 17.5 L42.5 17.2 Q38 21.2 26 20.6 Z" fill="#F3B23A" />
              <path d="M25 17.5 L42.5 17.2" stroke="rgba(0,0,0,0.25)" strokeWidth="0.5" />
            </g>
            {headphones && (
              <g>
                <path d="M12.5 13 Q18.5 4 25 10.5" stroke="#4a4950" strokeWidth="1.6" fill="none" strokeLinecap="round" />
                <rect x="10.6" y="12" width="3.8" height="5.8" rx="1.8" fill="var(--island-accent, #D85A30)" />
              </g>
            )}
          </g>
        </g>
        <g ref={r.zz} className="tc-zz-g" style={{ opacity: 0 }}>
          <text x="31" y="9" fontSize="7" fill="#AFA9EC" className="tc-z1">z</text>
          <text x="35" y="5" fontSize="5" fill="#AFA9EC" className="tc-z2">z</text>
        </g>
        <g ref={r.dots} className="tc-dots" style={{ opacity: 0 }}>
          <circle cx="30" cy="6" r="1" fill="#e4e4e7" />
          <circle cx="33.5" cy="4.6" r="1.2" fill="#e4e4e7" />
          <circle cx="37.5" cy="3.4" r="1.4" fill="#e4e4e7" />
        </g>
      </g>
    </svg>
  );
}
