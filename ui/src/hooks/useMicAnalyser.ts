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

export function useMicAnalyser(
  active: boolean,
  onSpeechResult?: (text: string) => void,
  onSilenceTimeout?: () => void
): MicAnalyserData {
  const [isListening, setIsListening] = useState(false);
  const [hasSpoken, setHasSpoken] = useState(false);
  const [transcript, setTranscript] = useState<string>('');
  const [error, setError] = useState<string | null>(null);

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
        recognition.lang = 'es-ES';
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
              if (onSpeechResult) onSpeechResult(trimmed);
            }
          }
        };

        recognition.onerror = (e: any) => {
          // 'not-allowed' → microphone permission denied
          if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
            console.warn('[STT] Microphone permission denied:', e.error);
            if (isMounted) setError('Permiso de micrófono denegado. Actívalo en la configuración de Windows.');
          } else {
            console.warn('[STT] SpeechRecognition error:', e.error);
          }
        };

        recognition.onend = () => {
          // Auto-restart if still active (WebView2 may stop it mid-session)
          if (isMounted && active) {
            try { recognition.start(); } catch { /* ignore */ }
          }
        };

        recognition.start();
        recognitionRef.current = recognition;
      } catch (err) {
        console.warn('[STT] SpeechRecognition init failed:', err);
      }
    }

    // ── 2. Web Audio Analyser + PCM capture for backend STT fallback ──────
    async function initMic() {
      try {
        // Request microphone access — this is the permission prompt in WebView2
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            sampleRate: 16000,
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
        const audioCtx = new AudioCtx({ sampleRate: 16000 });
        audioCtxRef.current = audioCtx;

        const source = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 512;
        analyser.smoothingTimeConstant = 0.8;
        source.connect(analyser);
        analyserRef.current = analyser;

        // ── PCM capture: try AudioWorklet first, fall back to ScriptProcessor
        pcmChunksRef.current = [];
        let pcmNodeConnected = false;

        try {
          const blob = new Blob([WORKLET_CODE], { type: 'application/javascript' });
          const workletUrl = URL.createObjectURL(blob);
          await audioCtx.audioWorklet.addModule(workletUrl);
          URL.revokeObjectURL(workletUrl);

          const workletNode = new AudioWorkletNode(audioCtx, 'pcm-capture');
          workletNode.port.onmessage = (ev) => {
            if (!isTranscribingRef.current) {
              pcmChunksRef.current.push(new Float32Array(ev.data));
            }
          };
          source.connect(workletNode);
          workletNode.connect(audioCtx.destination);
          pcmNodeConnected = true;
          console.log('[MicAnalyser] AudioWorklet PCM capture active.');
        } catch (workletErr) {
          console.warn('[MicAnalyser] AudioWorklet unavailable, using ScriptProcessor fallback:', workletErr);
        }

        // ScriptProcessor fallback (deprecated but still works in older WebView2)
        if (!pcmNodeConnected) {
          try {
            // @ts-ignore — deprecated API used only as fallback
            const scriptNode = audioCtx.createScriptProcessor(4096, 1, 1);
            scriptNode.onaudioprocess = (e: AudioProcessingEvent) => {
              if (!isTranscribingRef.current) {
                const input = e.inputBuffer.getChannelData(0);
                pcmChunksRef.current.push(new Float32Array(input));
              }
            };
            source.connect(scriptNode);
            scriptNode.connect(audioCtx.destination);
            pcmNodeConnected = true;
            console.log('[MicAnalyser] ScriptProcessor PCM capture active (fallback).');
          } catch (spErr) {
            console.warn('[MicAnalyser] ScriptProcessor also unavailable:', spErr);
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

            // At least 0.3 s of audio to avoid noise pings
            if (merged.length > audioCtx.sampleRate * 0.3) {
              setTranscript('Procesando voz...');
              const wavBlob = encodeWav(merged, audioCtx.sampleRate);
              const text = await KokoApiService.transcribeAudio(wavBlob);
              if (text && text.trim()) {
                setTranscript(text);
                lastFinalTranscriptRef.current = text;
                if (onSpeechResult) onSpeechResult(text);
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

          // VAD threshold (desktop microphones)
          if (smoothed > 0.025) {
            speechDetectedRef.current = true;
            setHasSpoken(true);
            silenceStartRef.current = null;
          } else if (speechDetectedRef.current) {
            if (silenceStartRef.current === null) {
              silenceStartRef.current = now;
            } else if (now - silenceStartRef.current > 1000) {
              if (lastFinalTranscriptRef.current && onSpeechResult) {
                onSpeechResult(lastFinalTranscriptRef.current);
              } else {
                // Fallback: send PCM to backend (Groq Whisper / Google STT)
                triggerBackendStt();
              }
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
  }, [active, onSpeechResult, onSilenceTimeout]);

  return { volume, isListening, hasSpoken, transcript, error };
}
