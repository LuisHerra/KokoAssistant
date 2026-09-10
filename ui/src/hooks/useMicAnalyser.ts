import { useEffect, useRef, useState } from 'react';
import { KokoApiService } from '../services/kokoApi';

export interface MicAnalyserData {
  volume: number; // 0 to 1 smooth RMS
  isListening: boolean;
  hasSpoken: boolean;
  transcript: string;
  error: string | null;
}

// ── WAV encoder (unchanged — used for backend STT fallback) ──────────────────
function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  const writeString = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
  };

  writeString(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  writeString(8, 'WAVE');
  writeString(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeString(36, 'data');
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }

  return new Blob([buffer], { type: 'audio/wav' });
}

// ── PCM capture via AudioWorklet (preferred) with ScriptProcessor fallback ──
const WORKLET_CODE = `
class PcmCapture extends AudioWorkletProcessor {
  constructor() { super(); this._buf = []; }
  process(inputs) {
    const ch = inputs[0]?.[0];
    if (ch) this.port.postMessage(ch.slice());
    return true;
  }
}
registerProcessor('pcm-capture', PcmCapture);
`;

const BCP47_LANG_MAP: Record<string, string> = {
  es: 'es-ES', en: 'en-US', fr: 'fr-FR', de: 'de-DE', it: 'it-IT', pt: 'pt-PT',
  ca: 'ca-ES', gl: 'gl-ES', eu: 'eu-ES', zh: 'zh-CN', ja: 'ja-JP', ko: 'ko-KR',
  ru: 'ru-RU', ar: 'ar-SA', hi: 'hi-IN', nl: 'nl-NL', pl: 'pl-PL', sv: 'sv-SE',
  tr: 'tr-TR', uk: 'uk-UA', el: 'el-GR', he: 'he-IL', ro: 'ro-RO', cs: 'cs-CZ',
  hu: 'hu-HU', da: 'da-DK', fi: 'fi-FI', no: 'nb-NO', id: 'id-ID', vi: 'vi-VN',
  th: 'th-TH'
};

function getActiveLanguage(): string {
  return localStorage.getItem('koko_stt_language') || 'es';
}

function getBrowserLanguageTag(langCode: string): string {
  if (!langCode || langCode === 'auto') {
    return typeof navigator !== 'undefined' && navigator.language ? navigator.language : 'es-ES';
  }
  return BCP47_LANG_MAP[langCode.toLowerCase()] || langCode;
}

export function useMicAnalyser(
  active: boolean,
  onSpeechResult?: (text: string) => void,
  onSilenceTimeout?: () => void
): MicAnalyserData {
  const [isListening, setIsListening] = useState(false);
  const [hasSpoken, setHasSpoken] = useState(false);
  const [transcript, setTranscript] = useState<string>('');
  const [error, setError] = useState<string | null>(null);

  const onSpeechResultRef = useRef(onSpeechResult);
  onSpeechResultRef.current = onSpeechResult;
  const onSilenceTimeoutRef = useRef(onSilenceTimeout);
  onSilenceTimeoutRef.current = onSilenceTimeout;

  const volumeRef = useRef<number>(0);
  const [volume, setVolume] = useState<number>(0);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const animFrameIdRef = useRef<number>(0);
  const silenceStartRef = useRef<number | null>(null);
  const speechDetectedRef = useRef<boolean>(false);
  const recognitionRef = useRef<any>(null);
  const lastFinalTranscriptRef = useRef<string>('');

  const pcmChunksRef = useRef<Float32Array[]>([]);
  const isTranscribingRef = useRef<boolean>(false);

  useEffect(() => {
    if (!active) {
      cleanup();
      setIsListening(false);
      setHasSpoken(false);
      setTranscript('');
      setError(null);
      speechDetectedRef.current = false;
      silenceStartRef.current = null;
      lastFinalTranscriptRef.current = '';
      pcmChunksRef.current = [];
      return;
    }

    let isMounted = true;

    // ── 1. Web Speech Recognition (STT) — native browser API ──────────────
    const SpeechRecognition =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;

    if (SpeechRecognition) {
      try {
        const recognition = new SpeechRecognition();
        recognition.continuous = true;
        recognition.interimResults = true;
        const currentLang = getActiveLanguage();
        recognition.lang = getBrowserLanguageTag(currentLang);
        recognition.maxAlternatives = 1;

        recognition.onresult = (event: any) => {
          let currentTranscript = '';
          let isFinal = false;

          for (let i = event.resultIndex; i < event.results.length; i++) {
            const res = event.results[i];
            currentTranscript += res[0].transcript;
            if (res.isFinal) isFinal = true;
          }

          const trimmed = currentTranscript.trim();
          if (trimmed) {
            setTranscript(trimmed);
            setHasSpoken(true);
            speechDetectedRef.current = true;

            if (isFinal && trimmed !== lastFinalTranscriptRef.current) {
              lastFinalTranscriptRef.current = trimmed;
              onSpeechResultRef.current?.(trimmed);
            }
          }
        };

        recognition.onerror = (e: any) => {
          // In WebView2 / embedded browsers, SpeechRecognition fails with 'service-not-allowed'
          // or 'network' because Google speech backend is not connected.
          // Do NOT trigger a fatal mic error here — fallback to backend STT instead.
          console.warn('[STT] Web Speech recognition unavailable, using backend STT fallback:', e?.error);
        };

        recognition.onend = () => {
          // Auto-restart only if Web Speech was actually working and active
          if (isMounted && active && recognitionRef.current) {
            try { recognition.start(); } catch { /* ignore */ }
          }
        };

        recognition.start();
        recognitionRef.current = recognition;
      } catch (err) {
        console.warn('[STT] SpeechRecognition init not supported, using backend STT fallback:', err);
      }
    }

    // ── 2. Web Audio Analyser + PCM capture for backend STT fallback ──────
    async function initMic() {
      try {
        if (!navigator?.mediaDevices?.getUserMedia) {
          throw new Error('navigator.mediaDevices.getUserMedia no está disponible en este entorno.');
        }

        // Request microphone access using standard hardware audio constraints
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });

        if (!isMounted) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }

        mediaStreamRef.current = stream;
        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        const audioCtx = new AudioCtx();
        if (audioCtx.state === 'suspended') {
          await audioCtx.resume();
        }
        audioCtxRef.current = audioCtx;

        const source = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 512;
        analyser.smoothingTimeConstant = 0.8;
        source.connect(analyser);
        analyserRef.current = analyser;

        // Zero-gain node to keep graph alive without playing mic to speakers
        const muteNode = audioCtx.createGain();
        muteNode.gain.value = 0;
        muteNode.connect(audioCtx.destination);

        // ── PCM capture: ScriptProcessor + AudioWorklet fallback ──
        pcmChunksRef.current = [];
        let pcmNodeConnected = false;

        try {
          // @ts-ignore — ScriptProcessor is synchronous and highly reliable across all WebView2 versions
          const scriptNode = audioCtx.createScriptProcessor(4096, 1, 1);
          scriptNode.onaudioprocess = (e: AudioProcessingEvent) => {
            if (!isTranscribingRef.current) {
              const input = e.inputBuffer.getChannelData(0);
              pcmChunksRef.current.push(new Float32Array(input));
              // Keep maximum ~0.6s of pre-roll before speech starts to avoid leading dead silence
              if (!speechDetectedRef.current && pcmChunksRef.current.length > 8) {
                pcmChunksRef.current.shift();
              }
            }
          };
          source.connect(scriptNode);
          scriptNode.connect(muteNode);
          pcmNodeConnected = true;
          console.log('[MicAnalyser] ScriptProcessor PCM capture active.');
        } catch (spErr) {
          console.warn('[MicAnalyser] ScriptProcessor failed, attempting AudioWorklet:', spErr);
        }

        if (!pcmNodeConnected) {
          try {
            const blob = new Blob([WORKLET_CODE], { type: 'application/javascript' });
            const workletUrl = URL.createObjectURL(blob);
            await audioCtx.audioWorklet.addModule(workletUrl);

            const workletNode = new AudioWorkletNode(audioCtx, 'pcm-capture');
            workletNode.port.onmessage = (ev) => {
              if (!isTranscribingRef.current) {
                pcmChunksRef.current.push(new Float32Array(ev.data));
                if (!speechDetectedRef.current && pcmChunksRef.current.length > 8) {
                  pcmChunksRef.current.shift();
                }
              }
            };
            source.connect(workletNode);
            workletNode.connect(muteNode);
            pcmNodeConnected = true;
            console.log('[MicAnalyser] AudioWorklet PCM capture active.');
          } catch (workletErr) {
            console.warn('[MicAnalyser] AudioWorklet also unavailable:', workletErr);
          }
        }

        setIsListening(true);
        setError(null);

        // ── VAD (Voice Activity Detection) + backend STT trigger ──────────
        const dataArray = new Uint8Array(analyser.frequencyBinCount);
        let lastStateUpdate = performance.now();

        const triggerBackendStt = async () => {
          if (isTranscribingRef.current || pcmChunksRef.current.length === 0) return;
          isTranscribingRef.current = true;

          try {
            let totalLen = 0;
            for (const chunk of pcmChunksRef.current) totalLen += chunk.length;
            const merged = new Float32Array(totalLen);
            let off = 0;
            for (const chunk of pcmChunksRef.current) { merged.set(chunk, off); off += chunk.length; }
            pcmChunksRef.current = [];

            // At least 0.25 s of audio to avoid noise pings
            if (merged.length > audioCtx.sampleRate * 0.25) {
              setTranscript('Procesando voz...');

              // Digital gain auto-boost if microphone input is quiet
              let maxAmp = 0;
              for (let i = 0; i < merged.length; i++) {
                const a = Math.abs(merged[i]);
                if (a > maxAmp) maxAmp = a;
              }
              if (maxAmp > 0.003 && maxAmp < 0.7) {
                const boost = Math.min(5.0, 0.75 / maxAmp);
                for (let i = 0; i < merged.length; i++) {
                  merged[i] = merged[i] * boost;
                }
              }

              const wavBlob = encodeWav(merged, audioCtx.sampleRate);
              const currentLang = getActiveLanguage();
              const text = await KokoApiService.transcribeAudio(wavBlob, currentLang);
              if (text && text.trim()) {
                setTranscript(text);
                lastFinalTranscriptRef.current = text;
                onSpeechResultRef.current?.(text);
              } else {
                setTranscript('No se pudo entender la voz.');
              }
            }
          } catch (e) {
            console.warn('[STT Fallback] Error processing speech:', e);
          } finally {
            isTranscribingRef.current = false;
          }
        };

        const updateVolume = () => {
          if (!analyserRef.current) return;
          analyserRef.current.getByteFrequencyData(dataArray);

          let sumSquares = 0;
          for (let i = 0; i < dataArray.length; i++) {
            const normalized = dataArray[i] / 255;
            sumSquares += normalized * normalized;
          }
          const rms = Math.sqrt(sumSquares / dataArray.length);
          const smoothed = volumeRef.current * 0.85 + rms * 0.15;
          volumeRef.current = smoothed;

          const now = performance.now();

          // VAD threshold (optimized for desktop microphones)
          if (smoothed > 0.012) {
            speechDetectedRef.current = true;
            setHasSpoken(true);
            silenceStartRef.current = null;
          } else if (speechDetectedRef.current) {
            if (silenceStartRef.current === null) {
              silenceStartRef.current = now;
            } else if (now - silenceStartRef.current > 750) {
              triggerBackendStt();
              silenceStartRef.current = null;
              speechDetectedRef.current = false;
            }
          }

          if (now - lastStateUpdate > 32) {
            setVolume(smoothed);
            lastStateUpdate = now;
          }

          animFrameIdRef.current = requestAnimationFrame(updateVolume);
        };

        animFrameIdRef.current = requestAnimationFrame(updateVolume);
      } catch (err: any) {
        if (!isMounted) return;
        // Provide a meaningful error message based on the DOMException type
        const name = err?.name ?? '';
        if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
          console.warn('[MicAnalyser] Microphone permission denied.');
          setError('Permiso de micrófono denegado. Actívalo en Configuración → Privacidad → Micrófono.');
        } else if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
          setError('No se encontró ningún micrófono conectado.');
        } else {
          console.warn('[MicAnalyser] Microphone unavailable:', err);
          setError('Micrófono no disponible: ' + (err?.message ?? 'error desconocido'));
        }
        setIsListening(false);
      }
    }

    initMic();

    function cleanup() {
      if (recognitionRef.current) {
        try { recognitionRef.current.stop(); } catch { /* ignore */ }
        recognitionRef.current = null;
      }
      if (animFrameIdRef.current) {
        cancelAnimationFrame(animFrameIdRef.current);
      }
      if (mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach((track) => track.stop());
        mediaStreamRef.current = null;
      }
      if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
        audioCtxRef.current.close();
        audioCtxRef.current = null;
      }
      volumeRef.current = 0;
      pcmChunksRef.current = [];
    }

    return () => {
      isMounted = false;
      cleanup();
    };
  }, [active]);

  return { volume, isListening, hasSpoken, transcript, error };
}
