import { useCallback, useEffect, useRef, useState } from 'react';
import { KokoApiService } from '../services/kokoApi';
import { HugeiconsIcon } from '@hugeicons/react';
import {
  ArrowRight01Icon,
  Clock01Icon,
  Copy01Icon,
  StopIcon,
  VolumeHighIcon,
  Settings02Icon,
  GameController03Icon,
  MicOff01Icon,
  Moon02Icon,
  NextIcon,
  PauseIcon,
  PlayIcon,
  PreviousIcon,
  Shield01Icon,
  WifiOff01Icon,
} from '@hugeicons/core-free-icons';
import VoicePill from '../components/reactbits/VoicePill';
import ThoughtLine from '../components/reactbits/ThoughtLine';
import ElasticSlider from '../components/reactbits/ElasticSlider';
import StatusMark from '../components/reactbits/StatusMark';
import { Toucan } from './Toucan';
import { Eyes } from './Eyes';
import { ClaudeMascot } from './ClaudeMascot';
import { Markdown } from './Markdown';
import { getAudioLevel, type IslandState, type Track } from './islandState';
import { isSpeaking, prefs, speak, stopSpeaking, systemVolume, toWav16k } from './runtime';

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

/**
 * Ctrl+Shift+K: type or talk. Ctrl+Shift+M: opens straight into listening (autoListen).
 *
 * Voice "as streamed as possible": we record in ~0.9 s chunks; each time one
 * arrives, everything recorded so far is transcribed and the text updates live
 * in the field. When it detects ~1.3 s of silence after you've spoken, it stops,
 * does the final transcription and sends.
 */
const CHUNK_MS = 900;
const SILENCE_MS = 1300;
const SPEECH_RMS = 0.035;
const MAX_MS = 30000;

export function ComposeView({ onSubmit, onClose, onOpenPanel, autoListen }: {
  onSubmit: (text: string) => void;
  onClose: () => void;
  onOpenPanel?: (tab: 'history' | 'settings') => void;
  autoListen?: boolean;
}) {
  const [text, setText] = useState('');
  const [status, setStatus] = useState<'idle' | 'recording' | 'transcribing'>('idle');
  const inputRef = useRef<HTMLInputElement>(null);
  const rec = useRef<{
    mr: MediaRecorder; chunks: Blob[]; stream: MediaStream; ctx: AudioContext;
    inflight: boolean; pendingPartial: boolean; spoke: boolean; lastVoice: number; t0: number; raf: number; stopped: boolean;
  } | null>(null);
  const level = useRef(0);
  const getLevel = useCallback(() => level.current, []);
  const lang = prefs().sttLanguage;
  const langArg = lang === 'auto' ? undefined : lang;

  useEffect(() => {
    const t = window.setTimeout(() => (autoListen ? startRec() : inputRef.current?.focus()), 80);
    return () => { window.clearTimeout(t); stopRec(true); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const transcribePartial = async () => {
    const r = rec.current;
    if (!r || r.stopped) return;
    if (r.inflight) { r.pendingPartial = true; return; }
    r.inflight = true;
    const blob = new Blob(r.chunks, { type: r.mr.mimeType || 'audio/webm' });
    const partial = (await KokoApiService.transcribeAudio(await toWav16k(blob).catch(() => blob), langArg).catch(() => '')).trim();
    if (rec.current === r && !r.stopped && partial) setText(partial);
    r.inflight = false;
    if (r.pendingPartial && !r.stopped) { r.pendingPartial = false; transcribePartial(); }
  };

  const startRec = async () => {
    if (rec.current) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      const mr = new MediaRecorder(stream);
      const ctx = new AudioContext();
      const an = ctx.createAnalyser();
      an.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(an);
      const buf = new Float32Array(an.fftSize);
      const r = { mr, chunks: [] as Blob[], stream, ctx, inflight: false, pendingPartial: false, spoke: false,
        lastVoice: performance.now(), t0: performance.now(), raf: 0, stopped: false };
      rec.current = r;
      mr.ondataavailable = (e) => {
        if (!e.data.size) return;
        r.chunks.push(e.data);
        if (r.spoke) transcribePartial();
      };
      mr.start(CHUNK_MS);
      setText('');
      setStatus('recording');
      // level (eyes + pill) and silence detection
      const loop = () => {
        if (rec.current !== r) return;
        an.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);
        level.current = Math.min(1, rms * 9);
        const now = performance.now();
        if (rms > SPEECH_RMS) { r.spoke = true; r.lastVoice = now; }
        if ((r.spoke && now - r.lastVoice > SILENCE_MS) || now - r.t0 > MAX_MS) { stopRec(false); return; }
        r.raf = requestAnimationFrame(loop);
      };
      r.raf = requestAnimationFrame(loop);
    } catch {
      setStatus('idle');
    }
  };

  const stopRec = async (cancel: boolean) => {
    const r = rec.current;
    if (!r || r.stopped) return;
    r.stopped = true;
    cancelAnimationFrame(r.raf);
    level.current = 0;
    await new Promise<void>((res) => {
      if (r.mr.state === 'inactive') return res();
      r.mr.onstop = () => res();
      r.mr.stop();
    });
    r.stream.getTracks().forEach((t) => t.stop());
    r.ctx.close().catch(() => {});
    rec.current = null;
    if (cancel || !r.spoke) { setStatus('idle'); return; }
    setStatus('transcribing');
    const blob = new Blob(r.chunks, { type: r.mr.mimeType || 'audio/webm' });
    const heard = (await KokoApiService.transcribeAudio(await toWav16k(blob).catch(() => blob), langArg).catch(() => '')).trim();
    setStatus('idle');
    if (heard) { setText(heard); onSubmit(heard); }
  };

  const busy = status !== 'idle';
  return (
    <div className="iv-compose-wrap">
      <div className="iv-row iv-compose" data-busy={busy || undefined}>
        <form className="iv-grow" onSubmit={(e) => { e.preventDefault(); if (text.trim()) onSubmit(text.trim()); }}>
          <input
            ref={inputRef}
            className="iv-input"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Escape') { if (busy) stopRec(true); else onClose(); } }}
            placeholder={status === 'recording' ? 'Te escucho…' : status === 'transcribing' ? 'Transcribiendo…' : 'Pregúntale algo a Koko'}
            aria-label="Escribe a Koko"
            readOnly={busy}
            data-live={status === 'recording' || undefined}
          />
        </form>
        {/* while you're speaking the left icons are hidden so they don't overlap the pill */}
        {onOpenPanel && !busy && (
          <>
            <button className="iv-icon" onClick={() => onOpenPanel('history')} aria-label="Historial" title="Historial">
              <HugeiconsIcon icon={Clock01Icon} size={17} />
            </button>
            <button className="iv-icon" onClick={() => onOpenPanel('settings')} aria-label="Ajustes" title="Ajustes">
              <HugeiconsIcon icon={Settings02Icon} size={17} />
            </button>
          </>
        )}
        <VoicePill
          mode="toggle"
          reactive="external"
          getLevel={getLevel}
          active={status === 'recording'}
          size={30}
          accentColor="#f4f4f5"
          background="rgba(255,255,255,0.10)"
          iconColor="#d4d4d8"
          ariaLabel={status === 'recording' ? 'Terminar' : 'Hablar'}
          onStart={() => { if (!rec.current) startRec(); }}
          onStop={({ reason }) => { if (rec.current) stopRec(reason === 'cancel' || reason === 'escape' || reason === 'unmount'); }}
        />
      </div>
      <div className="iv-compose-eyes">
        <Eyes mood={status === 'recording' ? 'listening' : status === 'transcribing' ? 'thinking' : 'idle'} size={0.85} getLevel={getLevel} />
      </div>
    </div>
  );
}

export function IdleView({ online, mini }: { online?: boolean | null; mini?: boolean }) {
  return (
    <div className={`iv-row${mini ? ' iv-mini' : ''}`} title={online === false ? 'Koko no está conectado' : 'Ctrl+Shift+K para hablar con Koko'}
      aria-label={online === false ? 'Koko sin conexión' : 'Koko'}>
      {/* the eyes turn red when there's no connection to the daemon */}
      <Eyes mood="idle" color={online === false ? '#F09595' : undefined} size={mini ? 0.75 : 1} />
    </div>
  );
}

export function SleepView() {
  return (
    <div className="iv-row iv-center">
      <Toucan mood="sleeping" size={24} />
    </div>
  );
}

export function ListeningView({ s }: { s: Extract<IslandState, { kind: 'listening' }> }) {
  return (
    <div className="iv-col">
      <div className="iv-row">
        <Toucan mood={s.mode === 'dictate' ? 'dictating' : 'listening'} getLevel={getAudioLevel} />
        <span className="iv-label">{s.mode === 'dictate' ? 'Dictando' : 'Te escucho'}</span>
        <div className="iv-push">
          <VoicePill
            active
            reactive="external"
            getLevel={getAudioLevel}
            mode="hold"
            size={30}
            accentColor="#f4f4f5"
            background="rgba(255,255,255,0.10)"
            iconColor="#d4d4d8"
          />
        </div>
      </div>
      {s.partial && <div className="iv-partial">{s.partial}<span className="iv-caret" /></div>}
    </div>
  );
}

export function ThinkingView({ s, onStop }: { s: Extract<IslandState, { kind: 'thinking' }>; onStop?: () => void }) {
  return (
    <div className="iv-row iv-top">
      {s.background ? <ClaudeMascot size={1.1} working={s.working} /> : <Toucan mood={s.working ? 'thinking' : 'idle'} />}
      <div className="iv-grow">
        <ThoughtLine
          label={s.title ?? 'Pensando…'}
          doneLabel="Pensado en"
          steps={s.steps}
          working={s.working}
          fontSize={14}
          color="var(--island-fg)"
          glyphColor="var(--island-accent)"
        />
      </div>
      {onStop && s.working && (
        <button className="ans-btn" onClick={onStop} aria-label="Detener tarea">
          <HugeiconsIcon icon={StopIcon} size={14} /> Detener
        </button>
      )}
    </div>
  );
}

/** While revealing, close the **  ` that are left open so raw markers don't show. */
function closeOpenMarks(t: string) {
  if ((t.match(/```/g)?.length ?? 0) % 2) return t + '\n```';
  if ((t.match(/\*\*/g)?.length ?? 0) % 2) t += '**';
  if ((t.replace(/```/g, '').match(/`/g)?.length ?? 0) % 2) t += '`';
  return t;
}

export function AnswerView({ s, onFollowUp }: { s: Extract<IslandState, { kind: 'answer' }>; onFollowUp?: () => void }) {
  // Progressive reveal (by words) while it speaks
  const [n, setN] = useState(0);
  const [copied, setCopied] = useState(false);
  const [talking, setTalking] = useState(isSpeaking());
  useEffect(() => {
    setN(0);
    const id = window.setInterval(() => setN((v) => {
      if (v >= s.text.length) return v;
      const next = s.text.indexOf(' ', v + 3);
      return next < 0 ? s.text.length : next + 1;
    }), 28);
    return () => window.clearInterval(id);
  }, [s.text]);
  useEffect(() => {
    const id = window.setInterval(() => setTalking(isSpeaking()), 250);
    return () => window.clearInterval(id);
  }, []);
  const revealing = n < s.text.length;
  return (
    <div className="ans">
      <div className="ans-head">
        <Eyes mood={talking ? 'speaking' : 'happy'} size={0.7} getLevel={getAudioLevel} />
        {s.query && <span className="ans-q" title={s.query}>{s.query}</span>}
      </div>
      <div className="ans-body">
        <Markdown text={revealing ? closeOpenMarks(s.text.slice(0, n)) : s.text} />
        {revealing && <span className="iv-caret" />}
        {s.youtube && (
          <iframe className="iv-yt" src={s.youtube.embedUrl} title={s.youtube.title}
            allow="autoplay; encrypted-media; picture-in-picture" allowFullScreen />
        )}
      </div>
      <div className="ans-actions">
        <button className="ans-btn" onClick={() => { navigator.clipboard?.writeText(s.text); setCopied(true); window.setTimeout(() => setCopied(false), 1400); }}>
          <HugeiconsIcon icon={Copy01Icon} size={14} /> {copied ? 'Copiado' : 'Copiar'}
        </button>
        <button className="ans-btn" onClick={() => (talking ? stopSpeaking() : speak(s.text))}>
          <HugeiconsIcon icon={talking ? StopIcon : VolumeHighIcon} size={14} /> {talking ? 'Parar' : 'Escuchar'}
        </button>
        {onFollowUp && (
          <button className="ans-btn ans-btn-main" onClick={onFollowUp}>
            <HugeiconsIcon icon={ArrowRight01Icon} size={14} /> Seguir
          </button>
        )}
      </div>
    </div>
  );
}

export function MusicView({
  s,
  onToggle,
  onNext,
  onPrev,
  onSeek,
  compact,
}: {
  compact?: boolean;
  s: Extract<IslandState, { kind: 'music' }>;
  onToggle: () => void;
  onNext: () => void;
  onPrev: () => void;
  onSeek: (pos: number) => void;
}) {
  const t: Track = s.track;
  const [vol, setVol] = useState(70);
  // Real Windows volume: read on open, written as you drag (max ~1 every 60 ms)
  const volTimer = useRef(0);
  useEffect(() => {
    systemVolume().then((v) => v != null && setVol(Math.round(v * 100)));
  }, []);
  const changeVol = (v: number) => {
    setVol(v);
    window.clearTimeout(volTimer.current);
    volTimer.current = window.setTimeout(() => systemVolume(v / 100), 60);
  };
  return (
    <div className="iv-col iv-music">
      <div className="iv-row">
        <Toucan mood={s.playing ? 'music' : 'idle'} headphones />
        <img className="iv-cover" src={t.cover} alt="" />
        <div className="iv-grow iv-ellipsis">
          <div className="iv-title">{t.title}</div>
          <div className="iv-sub">
            {t.artist} · {t.source}
          </div>
        </div>
        <button className="iv-icon" onClick={onPrev} aria-label="Anterior">
          <HugeiconsIcon icon={PreviousIcon} size={18} />
        </button>
        <button className="iv-icon iv-icon-lg" onClick={onToggle} aria-label={s.playing ? 'Pausar' : 'Reproducir'}>
          <HugeiconsIcon icon={s.playing ? PauseIcon : PlayIcon} size={22} />
        </button>
        <button className="iv-icon" onClick={onNext} aria-label="Siguiente">
          <HugeiconsIcon icon={NextIcon} size={18} />
        </button>
      </div>
      <div className="iv-row iv-progress">
        <span className="iv-time">{fmt(t.position)}</span>
        <ElasticSlider
          className="iv-grow"
          value={t.position}
          maxValue={t.duration}
          onChangeEnd={onSeek}
          leftIcon={null}
          rightIcon={null}
          valuePosition="none"
          thickness={4}
          activeThickness={8}
          maxStretch={30}
          trackColor="rgba(255,255,255,0.18)"
          rangeColor="var(--island-fg)"
          ariaLabel="Progreso"
        />
        <span className="iv-time">{fmt(t.duration)}</span>
      </div>
      {!compact && <div className="iv-row iv-volume">
        <ElasticSlider
          value={vol}
          onChange={changeVol}
          onChangeEnd={(v) => systemVolume(v / 100)}
          valuePosition="none"
          thickness={4}
          activeThickness={8}
          maxStretch={24}
          wheel
          trackColor="rgba(255,255,255,0.18)"
          rangeColor="var(--island-fg)"
          iconColor="#a1a1aa"
          ariaLabel="Volumen"
          style={{ width: 170 }}
        />
      </div>}
    </div>
  );
}

export function DoneView({ s }: { s: Extract<IslandState, { kind: 'done' }> }) {
  return (
    <div className="iv-row">
      <Toucan mood={s.status === 'failed' ? 'error' : s.status === 'running' ? 'thinking' : 'done'} />
      <div className="iv-push">
        <StatusMark
          status={s.status ?? 'done'}
          label={s.label}
          color="var(--island-fg)"
          doneColor="#5DCAA5"
          errorColor="#F09595"
          fontSize={13}
          size={18}
        />
      </div>
    </div>
  );
}

export function DangerView({
  s,
  onCancel,
  onConfirm,
}: {
  s: Extract<IslandState, { kind: 'danger' }>;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <div className="iv-row iv-top">
      <Toucan mood="danger" />
      <div className="iv-grow">
        <div className="iv-title iv-danger-title">
          <HugeiconsIcon icon={Shield01Icon} size={16} color="#EF9F27" /> {s.title}
        </div>
        <div className="iv-sub iv-mb">{s.detail}</div>
        <div className="iv-actions">
          <button className="iv-btn" onClick={onCancel} autoFocus>
            Cancelar
          </button>
          <button className="iv-btn iv-btn-danger" onClick={onConfirm}>
            {s.confirmLabel ?? 'Confirmar'}
          </button>
        </div>
      </div>
    </div>
  );
}

type QuickKey = 'mute' | 'dnd' | 'gaming' | 'local';
const QUICK: Array<{ k: QuickKey; label: string; icon: typeof MicOff01Icon }> = [
  { k: 'mute', label: 'Silenciar', icon: MicOff01Icon },
  { k: 'dnd', label: 'No molestar', icon: Moon02Icon },
  { k: 'gaming', label: 'Gaming', icon: GameController03Icon },
  { k: 'local', label: 'Solo local', icon: WifiOff01Icon },
];

export function QuickSettingsView({ onOpenSettings }: { onOpenSettings: () => void }) {
  const [on, setOn] = useState<Record<QuickKey, boolean>>({ mute: false, dnd: false, gaming: false, local: true });
  const [ai, setAi] = useState<'local' | 'auto' | 'cloud'>('auto');
  const [voice, setVoice] = useState(60);
  return (
    <div className="iv-col iv-quick">
      <div className="iv-row">
        <Toucan mood="idle" size={28} />
        <span className="iv-title">Ajustes rápidos</span>
        <button className="iv-link iv-push" onClick={onOpenSettings}>
          Todos los ajustes <HugeiconsIcon icon={ArrowRight01Icon} size={14} />
        </button>
      </div>
      <div className="iv-toggles">
        {QUICK.map((q) => (
          <button
            key={q.k}
            className="iv-toggle"
            data-on={on[q.k] || undefined}
            aria-pressed={on[q.k]}
            onClick={() => setOn((o) => ({ ...o, [q.k]: !o[q.k] }))}
          >
            <span className="iv-toggle-ic">
              <HugeiconsIcon icon={q.icon} size={18} />
            </span>
            {q.label}
          </button>
        ))}
      </div>
      <div className="iv-row">
        <span className="iv-sub">Modo de IA</span>
        <div className="iv-seg iv-push" role="radiogroup" aria-label="Modo de IA">
          {(['local', 'auto', 'cloud'] as const).map((m) => (
            <button key={m} role="radio" aria-checked={ai === m} data-on={ai === m || undefined} onClick={() => setAi(m)}>
              {{ local: 'Local', auto: 'Auto', cloud: 'Nube' }[m]}
            </button>
          ))}
        </div>
      </div>
      <div className="iv-row">
        <span className="iv-sub">Voz de Koko</span>
        <ElasticSlider
          className="iv-grow"
          value={voice}
          onChange={setVoice}
          valuePosition="none"
          thickness={4}
          activeThickness={8}
          maxStretch={24}
          trackColor="rgba(255,255,255,0.18)"
          rangeColor="var(--island-fg)"
          iconColor="#a1a1aa"
          ariaLabel="Volumen de la voz de Koko"
        />
      </div>
    </div>
  );
}
