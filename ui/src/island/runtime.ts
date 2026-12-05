/**
 * Island runtime (formerly in QuickQueryModal):
 *  - preferences in localStorage (same keys as the classic window → nothing is lost)
 *  - local history
 *  - playback of Koko's voice (daemon TTS → Web Speech fallback)
 *  - daemon polling: connection, audio level and voice events (wake word)
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { KokoApiService, type StatusResponse } from '../services/kokoApi';

// ---------------------------------------------------------------- preferences
export interface Prefs {
  userName: string;
  ttsVoice: string;
  ttsRate: number;
  ttsMuted: boolean;
  verbosity: 'concise' | 'normal' | 'detailed';
  sttLanguage: string;
  /** Island always visible (mini version) or only when invoked. */
  alwaysVisible: boolean;
  /** Player always visible (pinned). If off, it appears on hover over the mini island. */
  showMusic: boolean;
  /** Aurora color: 'auto' (changes on its own), a preset or 'custom'. */
  auroraMode: string;
  auroraCustom: string;
}
const KEYS: Record<keyof Prefs, string> = {
  userName: 'koko_user_name',
  ttsVoice: 'koko_tts_voice',
  ttsRate: 'koko_tts_rate',
  ttsMuted: 'koko_tts_muted',
  verbosity: 'koko_verbosity',
  sttLanguage: 'koko_stt_language',
  alwaysVisible: 'koko_island_always_visible',
  showMusic: 'koko_island_show_music',
  auroraMode: 'koko_aurora_mode',
  auroraCustom: 'koko_aurora_custom',
};
export function prefs(): Prefs {
  const g = (k: keyof Prefs) => localStorage.getItem(KEYS[k]);
  return {
    userName: g('userName') ?? '',
    ttsVoice: g('ttsVoice') || 'es-ES-AlvaroNeural',
    ttsRate: Number(g('ttsRate')) || 1,
    ttsMuted: g('ttsMuted') === 'true',
    verbosity: (g('verbosity') as Prefs['verbosity']) || 'concise',
    sttLanguage: g('sttLanguage') || 'es',
    alwaysVisible: g('alwaysVisible') === 'true',
    showMusic: g('showMusic') === 'true',
    auroraMode: g('auroraMode') || 'auto',
    auroraCustom: g('auroraCustom') || '#2bd67b',
  };
}
export function setPref<K extends keyof Prefs>(k: K, v: Prefs[K]) {
  localStorage.setItem(KEYS[k], String(v));
  window.dispatchEvent(new Event('koko-prefs'));
}

// ---------------------------------------------------------------- history
export interface HistoryItem { query: string; result?: string; at: number }
const HISTORY_KEY = 'koko_quick_history';
function readHistory(): HistoryItem[] {
  try {
    const raw = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
    // legacy format: list of strings or {query/text}
    return (raw as any[]).map((h) => (typeof h === 'string' ? { query: h, at: 0 } : { query: h.query ?? h.text ?? '', result: h.result ?? h.response, at: h.at ?? h.timestamp ?? 0 })).filter((h) => h.query);
  } catch {
    return [];
  }
}
export function pushHistory(query: string, result?: string) {
  const items = [{ query, result, at: Date.now() }, ...readHistory().filter((h) => h.query !== query)].slice(0, 30);
  localStorage.setItem(HISTORY_KEY, JSON.stringify(items));
  window.dispatchEvent(new Event('koko-history'));
}
export function useHistory(): [HistoryItem[], () => void] {
  const [items, setItems] = useState(readHistory);
  useEffect(() => {
    const on = () => setItems(readHistory());
    window.addEventListener('koko-history', on);
    return () => window.removeEventListener('koko-history', on);
  }, []);
  return [items, () => { localStorage.removeItem(HISTORY_KEY); setItems([]); }];
}

// ---------------------------------------------------------------- voice (TTS)
let currentAudio: HTMLAudioElement | null = null;
let speakSeq = 0;
/** Real output level (0..1) while Koko is speaking: for the toucan's beak. */
let outLevel = 0;
export const getSpeakLevel = () => outLevel;
export const isSpeaking = () => !!currentAudio || !!window.speechSynthesis?.speaking;

export function stopSpeaking() {
  speakSeq++;
  currentAudio?.pause();
  currentAudio = null;
  window.speechSynthesis?.cancel();
  outLevel = 0;
  KokoApiService.stopAudio().catch(() => {});
}

export async function speak(text: string): Promise<void> {
  const p = prefs();
  if (p.ttsMuted || !text.trim()) return;
  stopSpeaking();
  const seq = ++speakSeq;
  const url = await KokoApiService.synthesizeTts(text, p.ttsVoice);
  if (seq !== speakSeq) return;
  if (url) {
    const audio = new Audio(url);
    audio.playbackRate = p.ttsRate;
    currentAudio = audio;
    try {
      const ctx = new AudioContext();
      const an = ctx.createAnalyser();
      an.fftSize = 256;
      ctx.createMediaElementSource(audio).connect(an);
      an.connect(ctx.destination);
      const buf = new Uint8Array(an.frequencyBinCount);
      const tick = () => {
        if (currentAudio !== audio) return void ctx.close();
        an.getByteFrequencyData(buf);
        outLevel = Math.min(1, (buf.reduce((a, b) => a + b, 0) / buf.length / 255) * 3);
        requestAnimationFrame(tick);
      };
      tick();
    } catch { /* without an analyser the beak uses the simulated level */ }
    await new Promise<void>((res) => {
      audio.onended = audio.onerror = () => res();
      audio.play().catch(() => res());
    });
    if (currentAudio === audio) { currentAudio = null; outLevel = 0; }
    return;
  }
  // Fallback: Web Speech API
  await new Promise<void>((res) => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = p.sttLanguage === 'auto' ? 'es-ES' : p.sttLanguage;
    u.rate = p.ttsRate;
    u.onend = u.onerror = () => res();
    window.speechSynthesis?.speak(u);
  });
}

// ---------------------------------------------------------------- daemon
export type VoiceEvent = NonNullable<StatusResponse['last_voice_event']>;

/** Polls the daemon: connection + voice events (wake word, queries spoken aloud). */
export interface BackgroundTask {
  id: string; prompt: string; project: string; status: 'running' | 'done' | 'error' | 'cancelled';
  steps: string[]; step_count: number; result: string; error: string; elapsed: number;
}

export function useDaemon(onVoiceEvent: (e: VoiceEvent) => void, onTask?: (t: BackgroundTask | null) => void) {
  const taskCb = useRef(onTask);
  taskCb.current = onTask;
  const [online, setOnline] = useState<boolean | null>(null);
  const lastId = useRef<number | null>(null);
  const cb = useRef(onVoiceEvent);
  cb.current = onVoiceEvent;
  const poll = useCallback(async () => {
    // getStatus returns sample data when offline: real connectivity comes from ping
    const ok = await KokoApiService.ping().catch(() => false);
    setOnline(ok);
    if (!ok) return;
    const s = await KokoApiService.getStatus().catch(() => null);
    const ev = s?.last_voice_event;
    if (ev?.id != null) {
      if (lastId.current === null) lastId.current = ev.id; // don't replay the previous event on startup
      else if (ev.id !== lastId.current) {
        lastId.current = ev.id;
        cb.current(ev);
      }
    }
    taskCb.current?.(((s as unknown as { background_task?: BackgroundTask })?.background_task) ?? null);
  }, []);
  useEffect(() => {
    poll();
    const id = window.setInterval(poll, 400);
    return () => window.clearInterval(id);
  }, [poll]);
  return online;
}

/** Hook that re-renders when the preferences change. */
export function usePrefs(): Prefs {
  const [p, setP] = useState(prefs);
  useEffect(() => {
    const on = () => setP(prefs());
    window.addEventListener('koko-prefs', on);
    window.addEventListener('storage', on);
    return () => { window.removeEventListener('koko-prefs', on); window.removeEventListener('storage', on); };
  }, []);
  return p;
}

/** Shows/hides the island's Tauri window. */
export async function setIslandWindowVisible(visible: boolean) {
  if (!('__TAURI_INTERNALS__' in window)) return;
  const { getCurrentWindow } = await import('@tauri-apps/api/window');
  const w = getCurrentWindow();
  if (visible) {
    await w.setAlwaysOnTop(true); // it comes to the front; it drops behind when you focus another app (Rust)
    await w.show();
  }
  else await w.hide();
}
// ---------------------------------------------------------------- Windows music (GSMTC)
export interface NowPlaying {
  title: string; artist: string; album: string; source: string;
  playing: boolean; position: number; duration: number; cover: string;
}

const prettySource = (s: string) => {
  const l = s.toLowerCase();
  if (l.includes('spotify')) return 'Spotify';
  if (l.includes('kokomusic')) return 'KokoMusic';
  if (l.includes('chrome')) return 'Chrome';
  if (l.includes('msedge') || l.includes('edge')) return 'Edge';
  if (l.includes('firefox')) return 'Firefox';
  if (l.includes('zune') || l.includes('media')) return 'Reproductor';
  return s.split(/[\\/!.]/).filter(Boolean)[0] || 'Música';
};

/** What's playing on Windows (null if nothing, or outside Tauri). Polls every 1.5 s. */
export function useNowPlaying(): NowPlaying | null {
  const [np, setNp] = useState<NowPlaying | null>(null);
  const key = useRef('');
  const cover = useRef('');
  useEffect(() => {
    if (!('__TAURI_INTERNALS__' in window)) return;
    let alive = true;
    const tick = async () => {
      const { invoke } = await import('@tauri-apps/api/core');
      // the cover is only requested when the track changes
      const peek = await invoke<NowPlaying | null>('media_now_playing', { withCover: false }).catch(() => null);
      if (!alive) return;
      if (!peek) { key.current = ''; setNp(null); return; }
      const k = peek.title + '|' + peek.artist;
      if (k !== key.current) {
        key.current = k;
        const full = await invoke<NowPlaying | null>('media_now_playing', { withCover: true }).catch(() => null);
        cover.current = full?.cover || '';
      }
      if (alive) setNp({ ...peek, cover: cover.current, source: prettySource(peek.source) });
    };
    tick();
    const id = window.setInterval(tick, 1500);
    return () => { alive = false; window.clearInterval(id); };
  }, []);
  return np;
}

export async function mediaControl(action: 'toggle' | 'next' | 'prev' | 'seek', seek?: number) {
  if (!('__TAURI_INTERNALS__' in window)) return false;
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<boolean>('media_control', { action, seek: seek ?? null }).catch(() => false);
}

/** System volume (0..1). Without set it only reads it. null outside Tauri. */
export async function systemVolume(set?: number): Promise<number | null> {
  if (!('__TAURI_INTERNALS__' in window)) return null;
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<number | null>('media_volume', { set: set ?? null }).catch(() => null);
}

/** Converts recorded audio (webm/opus) to 16 kHz mono WAV: the format every STT engine accepts. */
export async function toWav16k(blob: Blob): Promise<Blob> {
  const buf = await blob.arrayBuffer();
  const ctx = new AudioContext();
  let decoded: AudioBuffer;
  try { decoded = await ctx.decodeAudioData(buf); } finally { ctx.close().catch(() => {}); }
  const rate = 16000;
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(decoded.duration * rate)), rate);
  const src = off.createBufferSource();
  src.buffer = decoded;
  src.connect(off.destination);
  src.start();
  const pcm = (await off.startRendering()).getChannelData(0);
  const out = new DataView(new ArrayBuffer(44 + pcm.length * 2));
  const w = (o: number, s: string) => { for (let i = 0; i < s.length; i++) out.setUint8(o + i, s.charCodeAt(i)); };
  w(0, 'RIFF'); out.setUint32(4, 36 + pcm.length * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
  out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true);
  out.setUint32(24, rate, true); out.setUint32(28, rate * 2, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true);
  w(36, 'data'); out.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) out.setInt16(44 + i * 2, Math.max(-1, Math.min(1, pcm[i])) * 0x7fff, true);
  return new Blob([out], { type: 'audio/wav' });
}

/** Stops the Claude Code task that's running in the background. */
export async function cancelBackgroundTask() {
  const { kokoFetch, KokoApiService } = await import('../services/kokoApi');
  await kokoFetch(`${KokoApiService.baseUrl}/api/cancel`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'cancel', payload: { background: true } }),
  }).catch(() => {});
}

// ---------------------------------------------------------------- is Claude Code busy?
let ccBusy = false;
export function setClaudeBusy(v: boolean) {
  if (v === ccBusy) return;
  ccBusy = v;
  window.dispatchEvent(new Event('koko-cc'));
}
/** true while a Claude Code task is running (the mascot replaces the eyes). */
export function useClaudeBusy(): boolean {
  const [b, setB] = useState(ccBusy);
  useEffect(() => {
    const on = () => setB(ccBusy);
    window.addEventListener('koko-cc', on);
    return () => window.removeEventListener('koko-cc', on);
  }, []);
  return b;
}
