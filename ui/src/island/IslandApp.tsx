import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useMotionValueEvent, useSpring, useTransform } from 'motion/react';
import GradientASCII from '../components/reactbits/GradientASCII';
import Aurora from '../components/reactbits/Aurora';
import { useAuroraPalette } from './auroraPalette';
import { islandPath, SHOULDER } from './shape';
import { KOKO_VIOLET, lerpOklch, paletteFrom, vividFromUrl, type Oklch } from './albumColor';
import { type Track, demoTracks, inTauri, reportHitRect, sizeFor, useIslandBridge, type IslandState } from './islandState';
import {
  AnswerView,
  DangerView,
  DoneView,
  ComposeView,
  IdleView,
  ListeningView,
  MusicView,
  QuickSettingsView,
  SleepView,
  ThinkingView,
} from './views';
import { KokoApiService, type FileTransferData, type PendingConfirmation, type YouTubeEmbedData } from '../services/kokoApi';
import { PanelView } from './panel';
import { MapView, type MapData } from './MapView';
import { prefs, pushHistory, cancelBackgroundTask, isSpeaking, setClaudeBusy, mediaControl, type BackgroundTask, setIslandWindowVisible, speak, useNowPlaying, stopSpeaking, useDaemon, usePrefs } from './runtime';
import './island.css';

/** Ancho/alto máximos del lienzo ASCII (fijo para no reasignar buffers WebGL al animar). */
const SPRING = { stiffness: 380, damping: 30, mass: 0.9 };

export default function IslandApp() {
  const demo = !inTauri || new URLSearchParams(location.search).has('demo');
  const tracks = useMemo(demoTracks, []);
  const [trackIdx, setTrackIdx] = useState(0);
  const [state, setState] = useState<IslandState>({ kind: 'idle' });
  const compact = state.kind === 'idle' || state.kind === 'sleep';
  const isMusic = state.kind === 'music';
  // Dirección de la aurora: se sortea cada vez que la isla sale del modo compacto
  const [auroraDir, setAuroraDir] = useState<'top' | 'bottom'>('top');
  const wasCompact = useRef(compact);
  useEffect(() => {
    if (wasCompact.current && !compact) setAuroraDir(Math.random() < 0.5 ? 'top' : 'bottom');
    wasCompact.current = compact;
  }, [compact]);
  const prevRef = useRef<IslandState>(state);

  // ---------------- forma con muelle ----------------
  const p = usePrefs();
  /** Last real track (for the music card above the input). */
  const liveTrackRef = useRef<{ track: Track; playing: boolean } | null>(null);
  const aurora = useAuroraPalette(isMusic, p.auroraMode, p.auroraCustom);
  // Idle: hidden (or mini if 'always visible' is on)
  const size = state.kind === 'idle'
    ? (p.alwaysVisible ? { w: 92, h: 28 } : { w: 92, h: 0 })
    : state.kind === 'compose' && liveTrackRef.current
      ? { w: 480, h: 202 }
      : sizeFor(state);
  const w = useSpring(size.w, SPRING);
  const h = useSpring(size.h, SPRING);
  useEffect(() => {
    w.set(size.w);
    h.set(size.h);
  }, [size.w, size.h, w, h]);
  const outerW = useTransform(w, (v) => v + 2 * SHOULDER);
  const clip = useTransform([w, h], ([vw, vh]) => `path('${islandPath(vw as number, vh as number)}')`);

  // Rect clicable para Rust (click-through fuera de la forma)
  const rootRef = useRef<HTMLDivElement>(null);
  const lastHit = useRef('');
  const pushHit = useCallback(() => {
    const vw = w.get() + 2 * SHOULDER;
    const vh = h.get();
    const x = (window.innerWidth - vw) / 2;
    const key = `${Math.round(x)}:${Math.round(vw)}:${Math.round(vh)}`;
    if (key === lastHit.current) return;
    lastHit.current = key;
    reportHitRect(x, 0, vw, vh);
  }, [w, h]);
  useMotionValueEvent(w, 'change', pushHit);
  useMotionValueEvent(h, 'change', pushHit);
  useEffect(pushHit, [pushHit]);

  // ---------------- color del fondo ----------------
  const [target, setTarget] = useState<Oklch>(KOKO_VIOLET);
  const [colors, setColors] = useState<string[]>(() => paletteFrom(KOKO_VIOLET));
  const curColor = useRef<Oklch>(KOKO_VIOLET);
  const coverUrl = state.kind === 'music' ? state.track.cover : null;
  useEffect(() => {
    let alive = true;
    if (coverUrl) vividFromUrl(coverUrl).then((c) => alive && setTarget(c));
    else setTarget(KOKO_VIOLET);
    return () => {
      alive = false;
    };
  }, [coverUrl]);
  useEffect(() => {
    // transición de ~800 ms en OKLCH
    const from = curColor.current;
    const t0 = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / 800);
      const e = 1 - (1 - k) ** 3;
      const c = lerpOklch(from, target, e);
      curColor.current = c;
      setColors(paletteFrom(c));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target]);
  const accent = isMusic ? colors[1] : aurora[1];

  // ---------------- acciones ----------------
  const back = useCallback(() => {
    const p = prevRef.current;
    setState(p.kind === 'quick' ? { kind: 'idle' } : p);
  }, []);
  const go = useCallback(
    (s: IslandState) => {
      setState((cur) => {
        if (cur.kind !== 'quick' && cur.kind !== 'danger') prevRef.current = cur;
        return s;
      });
    },
    [],
  );
  const music = useCallback(
    (idx: number, playing = true): IslandState => ({ kind: 'music', track: { ...tracks[idx] }, playing }),
    [tracks],
  );

  // Avance de la canción
  useEffect(() => {
    if (state.kind !== 'music' || !state.playing) return;
    const id = window.setInterval(() => {
      setState((s) =>
        s.kind === 'music' && s.playing
          ? { ...s, track: { ...s.track, position: Math.min(s.track.duration, s.track.position + 1) } }
          : s,
      );
    }, 1000);
    return () => window.clearInterval(id);
  }, [state.kind, state.kind === 'music' && state.playing]);

  // ---------------- guion de demo ----------------
  const demoSteps = useMemo<Array<[string, () => void]>>(
    () => [
      ['Reposo', () => go({ kind: 'idle' })],
      ['Escribir', () => go({ kind: 'compose' })],
      ['Escuchando', () => go({ kind: 'listening', mode: 'command' })],
      ['Dictando', () => go({ kind: 'listening', mode: 'dictate', partial: 'mañana a las diez reunión con el equipo de diseño para' })],
      [
        'Pensando',
        () => {
          go({ kind: 'thinking', steps: ['Buscando en KokoMusic'], working: true });
          const add = (steps: string[], t: number) =>
            window.setTimeout(() => setState((s) => (s.kind === 'thinking' ? { ...s, steps } : s)), t);
          add(['Buscando en KokoMusic', 'Consultando el tiempo'], 900);
          add(['Buscando en KokoMusic', 'Consultando el tiempo', 'Redactando respuesta'], 1800);
          window.setTimeout(() => setState((s) => (s.kind === 'thinking' ? { ...s, working: false } : s)), 2800);
        },
      ],
      ['Respuesta', () => go({ kind: 'answer', query: '¿Qué me pongo hoy?', text: 'Hoy hará **19 °C** y sol en Madrid. Te sugiero:\n\n- Vaqueros y camiseta blanca\n- Una *sobrecamisa* ligera para la tarde\n\nPara la música he puesto algo de M83. Más ideas en [KOutfit](https://kokoworks.es/kcloths).' })],
      ['Música', () => go(music(trackIdx))],
      ['Hecho', () => {
        go({ kind: 'done', label: 'Enviando a tu móvil', status: 'running' });
        window.setTimeout(() => setState((s) => (s.kind === 'done' ? { ...s, label: 'Enviado a tu móvil', status: 'done' } : s)), 1400);
      }],
      ['Peligro', () => go({ kind: 'danger', title: '¿Borrar 12 archivos de Descargas?', detail: 'Irán a la papelera. Podrás recuperarlos.', confirmLabel: 'Borrar' })],
      ['Ajustes', () => go({ kind: 'quick' })],
      ['Gaming', () => go({ kind: 'sleep' })],
      ['Mapa', () => go({ kind: 'map', text: '**Estación de Atocha** · 42 min andando (3,4 km)', map: {
        center: { lat: 40.4074, lon: -3.6902 }, zoom: 14, title: 'Estación de Atocha', url: 'https://www.google.com/maps',
        markers: [{ lat: 40.4169, lon: -3.7035, kind: 'origin', name: 'Puerta del Sol' }, { lat: 40.4074, lon: -3.6902, kind: 'dest', name: 'Estación de Atocha' }],
        route: { mode: 'foot', distance_m: 3400, duration_s: 2520, geometry: { type: 'LineString', coordinates: [[-3.7035, 40.4169], [-3.7008, 40.4155], [-3.6980, 40.4129], [-3.6945, 40.4101], [-3.6920, 40.4086], [-3.6902, 40.4074]] } },
      } })],
      ['Claude Code', () => { setClaudeBusy(true); go({ kind: 'thinking', title: 'Claude Code · KokoMusic', background: true, working: true, steps: ['Leyendo login.ts', 'Editando login.ts', 'Ejecutando: npm test'] }); }],
    ],
    [go, music, trackIdx],
  );
  const demoIdx = useRef(0);
  const demoNext = useCallback(() => {
    demoIdx.current = (demoIdx.current + 1) % demoSteps.length;
    demoSteps[demoIdx.current][1]();
  }, [demoSteps]);
  // Ctrl+Shift+K: compose with text or voice → real daemon
  // Shows the result of a query (typed or spoken) in the island and speaks it
  const showResult = useCallback((query: string, r: {
    result_text?: string; status?: string; confirmation?: PendingConfirmation;
    youtube?: YouTubeEmbedData; transfer?: FileTransferData; map?: MapData;
  }) => {
    if (r.confirmation) {
      setState({ kind: 'danger', title: r.confirmation.title, detail: r.confirmation.detail,
        confirmLabel: r.confirmation.confirm_label, confirmationId: r.confirmation.id });
      return;
    }
    const text = r.result_text || (r.status === 'ok' ? 'Hecho.' : 'No he podido hacerlo.');
    pushHistory(query, text);
    if (r.map) {
      setState({ kind: 'map', map: r.map, text, query });
      speak(text.split('\n')[0].replace(/\*\*/g, ''));
      return;
    }
    if (r.transfer && r.transfer.status === 'success') {
      const verb = { copy: 'Copiado', move: 'Movido', delete: 'Borrado', rename: 'Renombrado' }[r.transfer.op];
      setState({ kind: 'done', label: `${verb}: ${r.transfer.fileName}`.slice(0, 60), status: 'done' });
    } else {
      setState({ kind: 'answer', text, query: query || undefined, youtube: r.youtube ? { embedUrl: r.youtube.embedUrl, title: r.youtube.title } : undefined });
    }
    speak(text);
  }, []);

  const submit = useCallback(async (text: string) => {
    stopSpeaking();
    go({ kind: 'thinking', steps: [text.length > 48 ? text.slice(0, 47) + '…' : text], working: true });
    const res = await KokoApiService.processInput(text, prefs().verbosity);
    showResult(text, {
      ...res,
      youtube: res.youtubeEmbed ?? (res.data?.youtube_embed as YouTubeEmbedData | undefined),
    });
  }, [go, showResult]);
  // Ctrl+Shift+K: if the island is showing something, hide it; if it's hidden, open compose
  const stateRef = useRef(state);
  stateRef.current = state;
  useIslandBridge(go, demoNext, (listen) => {
    const k = stateRef.current.kind;
    if (k === 'idle' || k === 'music') go({ kind: 'compose', listen });
    // Ctrl+Shift+M with the input already open (typing) → switch to listening
    else if (listen && k === 'compose' && !(stateRef.current as { listen?: boolean }).listen) go({ kind: 'compose', listen: true });
    else { stopSpeaking(); setState({ kind: 'idle' }); }
  });

  // ---- Real music from Windows: shows the card when a track starts and keeps it in sync
  const np = useNowPlaying();
  const npKey = np ? `${np.title}|${np.artist}` : '';
  const lastNpKey = useRef('');
  useEffect(() => {
    if (!np) {
      liveTrackRef.current = null;
      setState((s) => (s.kind === 'music' ? { kind: 'idle' } : s));
      return;
    }
    const track = { title: np.title, artist: np.artist, source: np.source, cover: np.cover, duration: np.duration || 1, position: np.position };
    lastNpKey.current = npKey;
    liveTrackRef.current = { track, playing: np.playing };
    const keep = prefs().showMusic;
    setState((s) => {
      if (s.kind === 'music') return { ...s, track, playing: np.playing };
      // new track playing → show the card if the island wasn't busy
      if (s.kind === 'idle' && keep) return { kind: 'music', track, playing: np.playing };
      return s;
    });
  }, [np, npKey, p.showMusic]);

  // Voice events from the daemon (wake word "Oye Koko" → query → answer)
  // ---- Window visibility: only when there's something to show (or always if enabled)
  const shouldShow = state.kind !== 'idle' || p.alwaysVisible;
  useEffect(() => {
    if (shouldShow) { setIslandWindowVisible(true); return; }
    const t = window.setTimeout(() => setIslandWindowVisible(false), 380); // let it collapse first
    return () => window.clearTimeout(t);
  }, [shouldShow]);

  // ---- Auto-hide: answers and confirmations of "done" go back to idle on their own
  const hovering = useRef(false);
  /** The player is showing because of hover (not pinned). */
  const hoverMusic = useRef(false);
  const hoverOut = useRef(0);
  const hoverIn = () => {
    hovering.current = true;
    window.clearTimeout(hoverOut.current);
    const live = liveTrackRef.current;
    if (stateRef.current.kind === 'idle' && live) {
      hoverMusic.current = true;
      setState({ kind: 'music', track: live.track, playing: live.playing });
    }
  };
  useEffect(() => {
    if (state.kind !== 'answer' && state.kind !== 'done' && state.kind !== 'music') return;
    let t = 0;
    const schedule = (ms: number) => { window.clearTimeout(t); t = window.setTimeout(tryClose, ms); };
    const tryClose = () => {
      if (hovering.current || isSpeaking()) return schedule(1500); // don't close while you're reading or it's talking
      setState({ kind: 'idle' });
    };
    const len = state.kind === 'answer' ? state.text.length : 0;
    if (state.kind === 'music') return; // pinned or by hover: handled on pointer leave
    else schedule(state.kind === 'done' && state.status !== 'running' ? 2600 : 4000 + Math.min(8000, len * 45));
    return () => window.clearTimeout(t);
  }, [state.kind, state.kind === 'answer' ? state.text : state.kind === 'done' ? state.status : '']);

  // ---- Claude Code in the background: live steps in the island
  const lastTask = useRef<string>('');
  const onTask = (t: BackgroundTask | null) => {
    setClaudeBusy(!!t && t.status === 'running');
    if (!t || t.status !== 'running') return;
    const title = `Claude Code · ${t.project}`;
    const steps = t.steps.length ? t.steps : ['Preparando…'];
    const sig = `${t.id}:${t.step_count}`;
    if (sig === lastTask.current) return;
    lastTask.current = sig;
    setState((s) => {
      // don't interrupt if you're typing, reading the panel or confirming something
      if (s.kind === 'compose' || s.kind === 'panel' || s.kind === 'danger' || s.kind === 'quick') return s;
      return { kind: 'thinking', steps, working: true, title, background: true };
    });
  };

  const online = useDaemon((ev) => {
    if (ev.type === 'wakeword_detected') { stopSpeaking(); go({ kind: 'listening', mode: 'command' }); }
    else if (ev.type === 'query_thinking' && ev.query) go({ kind: 'thinking', steps: [ev.query], working: true });
    else if (ev.type === 'task_done') {
      lastTask.current = '';
      showResult(ev.query || 'Claude Code', { result_text: ev.result_text, status: ev.success === false ? 'error' : 'ok' });
    }
    else if (ev.type === 'query_processed') {
      showResult(ev.query || '', { result_text: ev.result_text, status: ev.success === false ? 'error' : 'ok',
        youtube: ev.youtube_embed, transfer: ev.transfer });
    }
  }, onTask);

  // Ctrl+Shift+X (Rust) → stop the voice
  useEffect(() => {
    if (!inTauri) return;
    let off: (() => void) | undefined;
    import('@tauri-apps/api/event').then(({ listen }) => listen('stop-speech', () => stopSpeaking()).then((u) => (off = u)));
    return () => off?.();
  }, []);

  const nextTrack = () => {
    const i = (trackIdx + 1) % tracks.length;
    setTrackIdx(i);
    setState(music(i));
  };
  const prevTrack = () => {
    const i = (trackIdx - 1 + tracks.length) % tracks.length;
    setTrackIdx(i);
    setState(music(i));
  };

  // Escape cierra ajustes / cancela
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (state.kind === 'quick' || state.kind === 'danger') back();
      else if (state.kind === 'panel' || state.kind === 'answer') { stopSpeaking(); setState({ kind: 'idle' }); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [state.kind, back]);


  let view: JSX.Element;
  switch (state.kind) {
    case 'idle': view = <IdleView online={online} mini />; break;
    case 'map': view = <MapView map={state.map} text={state.text} onClose={() => setState({ kind: 'idle' })} />; break;
    case 'panel': view = <PanelView tab={state.tab} onTab={(t) => setState({ kind: 'panel', tab: t })} onRun={submit} onClose={() => setState({ kind: 'idle' })} />; break;
    case 'compose': {
      const live = liveTrackRef.current;
      const composer = <ComposeView key={state.listen ? 'listen' : 'type'} autoListen={state.listen} onSubmit={submit} onClose={() => setState({ kind: 'idle' })} onOpenPanel={(t) => setState({ kind: 'panel', tab: t })} />;
      view = live ? (
        <div className="iv-col iv-stack">
          <MusicView s={{ kind: 'music', track: live.track, playing: live.playing }}
            onToggle={() => mediaControl('toggle')} onNext={() => mediaControl('next')}
            onPrev={() => mediaControl('prev')} onSeek={(pos) => mediaControl('seek', pos)} compact />
          {composer}
        </div>
      ) : composer;
      break;
    }
    case 'sleep': view = <SleepView />; break;
    case 'listening': view = <ListeningView s={state} />; break;
    case 'thinking': view = <ThinkingView s={state} onStop={state.background ? () => { cancelBackgroundTask(); setState({ kind: 'idle' }); } : undefined} />; break;
    case 'answer': view = <AnswerView s={state} onFollowUp={() => { stopSpeaking(); go({ kind: 'compose' }); }} />; break;
    case 'music':
      view = (
        <MusicView
          s={state}
          onToggle={() => { mediaControl('toggle'); setState((s) => (s.kind === 'music' ? { ...s, playing: !s.playing } : s)); }}
          onNext={() => (inTauri ? mediaControl('next') : nextTrack())}
          onPrev={() => (inTauri ? mediaControl('prev') : prevTrack())}
          onSeek={(p) => { mediaControl('seek', p); setState((s) => (s.kind === 'music' ? { ...s, track: { ...s.track, position: p } } : s)); }}
        />
      );
      break;
    case 'done': view = <DoneView s={state} />; break;
    case 'danger': {
      const cid = state.confirmationId;
      view = (
        <DangerView
          s={state}
          onCancel={() => {
            if (cid) KokoApiService.confirmAction(cid, false);
            back();
          }}
          onConfirm={async () => {
            if (!cid) {
              go({ kind: 'done', label: 'Movidos a la papelera', status: 'done' }); // demo
              return;
            }
            go({ kind: 'done', label: state.confirmLabel ?? 'Ejecutando', status: 'running' });
            const r = await KokoApiService.confirmAction(cid, true);
            setState({
              kind: 'done',
              label: (r.result_text || (r.status === 'ok' ? 'Hecho' : 'No se pudo completar')).slice(0, 60),
              status: r.status === 'ok' ? 'done' : 'failed',
            });
          }}
        />
      );
      break;
    }
    case 'quick': view = <QuickSettingsView onOpenSettings={() => go({ kind: 'panel', tab: 'settings' })} />; break;
  }

  return (
    <div className="island-root" ref={rootRef}>
      <motion.div
        className="island"
        data-kind={state.kind}
        style={{ width: outerW, height: h, clipPath: clip, ['--island-accent' as string]: accent }}
        onPointerEnter={hoverIn}
        // with click-through Windows sometimes doesn't fire 'enter': movement also counts
        onPointerMove={() => { if (!hovering.current || stateRef.current.kind === 'idle') hoverIn(); }}
        onPointerLeave={(e) => {
          hovering.current = false;
          // dragging a slider (volume/progress) past the edge: don't collapse
          const leave = () => {
            if (hovering.current || !hoverMusic.current || prefs().showMusic) return;
            hoverOut.current = window.setTimeout(() => {
              hoverMusic.current = false;
              setState((st) => (st.kind === 'music' ? { kind: 'idle' } : st));
            }, 450);
          };
          if (e.buttons) {
            const up = () => { window.removeEventListener('pointerup', up); leave(); };
            window.addEventListener('pointerup', up);
            return;
          }
          leave();
        }}
        onContextMenu={(e) => {
          e.preventDefault();
          state.kind === 'quick' ? back() : go({ kind: 'quick' });
        }}
      >
        {/* Fondo general: una sola Aurora al 80 %, con paleta que va cambiando (base azul + verde).
            Cada vez que la isla se despliega elige si cae desde arriba o sube desde abajo. */}
        <div
          className={`island-bg${auroraDir === 'bottom' ? ' island-bg-bottom' : ''}`}
          style={{ width: size.w + 2 * SHOULDER, height: Math.max(size.h, 1), opacity: compact || isMusic ? 0 : 1 }}
        >
          {!compact && (
            <Aurora
              key={auroraDir}
              colorStops={aurora}
              opacity={0.8}
              direction={auroraDir}
              amplitude={1}
              blend={0.6}
              speed={0.8}
              paused={isMusic}
              dpr={1}
            />
          )}
        </div>
        {/* Música: Gradient ASCII con el color vivo de la portada */}
        <div className="island-bg island-bg-fade" style={{ width: size.w + 2 * SHOULDER, height: Math.max(size.h, 1), opacity: isMusic ? 1 : 0 }}>
          {isMusic && (
            <GradientASCII
              colors={colors}
              shape="horizon"
              cellSize={10}
              density={0.75}
              glyphOpacity={0.9}
              glow={0.25}
              grain={0.04}
              speed={0.8}
              mouseInteraction
              clickEffect="none"
              dpr={1}
            />
          )}
        </div>
        <div className="island-static" style={{ opacity: compact ? 1 : 0, background: staticBg(isMusic ? colors : aurora) }} />
        <div className="island-veil" />
        {/* Entrance in CSS (not JS): it always finishes even if WebView2 slows down
            the window's requestAnimationFrame because it's in the background. */}
        <div
          key={viewKey(state)}
          className="island-content island-content-enter"
          style={{ paddingLeft: SHOULDER + 14, paddingRight: SHOULDER + 14 }}
        >
          {view}
        </div>
      </motion.div>

      {demo && (
        <div className="island-demo" role="toolbar" aria-label="Estados de demo">
          {demoSteps.map(([label, fn], i) => (
            <button
              key={label}
              data-on={demoIdx.current === i || undefined}
              onClick={() => {
                demoIdx.current = i;
                fn();
              }}
            >
              {label}
            </button>
          ))}
          <button onClick={nextTrack}>Siguiente canción</button>
          <span className="island-demo-hint">Clic derecho en la isla: ajustes rápidos</span>
        </div>
      )}
    </div>
  );
}

function viewKey(s: IslandState) {
  if (s.kind === 'listening') return `listening-${s.mode}`;
  if (s.kind === 'music') return 'music'; // no remontar al cambiar de canción
  return s.kind;
}

function staticBg(colors: string[]) {
  return `radial-gradient(120% 140% at 50% 120%, ${colors[1]}55 0%, ${colors[0]}33 40%, #07060a 75%)`;
}


