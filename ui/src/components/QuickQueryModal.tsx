import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Mic,
  Send,
  Search,
  History as HistoryIcon,
  Settings as SettingsIcon,
  X,
  Copy,
  Check,
  Volume2,
  VolumeX,
  Square,
  ChevronRight,
  Trash2,
  RefreshCw,
  Sliders,
  Radio,
  Cpu,
  CloudSun,
  Music,
  Folder,
  Timer,
  Lightbulb,
  CornerDownRight,
  Palette,
  Layers,
  User,
  Sparkles,
  FolderLock,
  Eye
} from 'lucide-react';
import { KokoApiService, ProcessInputResponse, isEdgeTtsVoice, FileTransferData } from '../services/kokoApi';
import { useMicAnalyser } from '../hooks/useMicAnalyser';
import { FileTransferVisualizer } from './FileTransferVisualizer';
import './QuickQueryModal.css';

interface HistoryItem {
  id: string;
  query: string;
  responseText: string;
  timestamp: string;
  status: 'ok' | 'error';
}

const QUICK_SUGGESTIONS = [
  { icon: Eye, text: 'Mira mi pantalla y dime qué ves' },
  { icon: CloudSun, text: '¿Qué tiempo hace hoy?' },
  { icon: Music, text: 'Reproduce música relajante' },
  { icon: Folder, text: 'Abre la carpeta de Descargas' },
  { icon: Timer, text: 'Pon un temporizador de 10 minutos' },
  { icon: Lightbulb, text: 'Explica qué es la computación cuántica' }
];

async function triggerFileTransferToast(transfer: FileTransferData, setFallback?: (t: FileTransferData | null) => void) {
  let handledByTauri = false;

  // 1. Try Tauri v2 core invoke
  try {
    const { invoke } = await import('@tauri-apps/api/core');
    await invoke('show_file_transfer_toast', { transfer });
    handledByTauri = true;
  } catch {
    // browser or webview fallback
  }

  // 2. Try Tauri event emit
  if (!handledByTauri) {
    try {
      const { emit } = await import('@tauri-apps/api/event');
      await emit('show-file-transfer-toast', transfer);
      handledByTauri = true;
    } catch {
      // no-op
    }
  }

  // 3. Try BroadcastChannel across windows/tabs
  try {
    const channel = new BroadcastChannel('koko_toast_channel');
    channel.postMessage({ type: 'SHOW_FILE_TRANSFER', transfer });
    channel.close();
  } catch {
    // no-op
  }

  // 4. If in pure browser dev environment without Tauri secondary window, show floating fallback overlay
  if (!handledByTauri && setFallback) {
    setFallback(transfer);
  }
}

export function QuickQueryModal() {
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [response, setResponse] = useState<ProcessInputResponse | null>(null);
  const [browserFallbackTransfer, setBrowserFallbackTransfer] = useState<FileTransferData | null>(null);

  useEffect(() => {
    if (!browserFallbackTransfer) return;
    const timer = setTimeout(() => {
      setBrowserFallbackTransfer(null);
    }, 4500);
    return () => clearTimeout(timer);
  }, [browserFallbackTransfer]);

  const [showResultPanel, setShowResultPanel] = useState(false);
  const [copied, setCopied] = useState(false);
  const [isVoiceActive, setIsVoiceActive] = useState(false);
  const [isClosing, setIsClosing] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);

  // Drawers / Panels
  const [activeDrawer, setActiveDrawer] = useState<'none' | 'history' | 'settings'>('none');

  // Status
  const [daemonOnline, setDaemonOnline] = useState<boolean | null>(null);
  const [backendMode, setBackendMode] = useState<string>('quality');

  // Theme & Depth customization
  const [dockTheme, setDockTheme] = useState<string>(() => localStorage.getItem('koko_dock_theme') || 'alabaster');
  const [frameDepth, setFrameDepth] = useState<string>(() => localStorage.getItem('koko_dock_depth') || 'deep');

  // Settings state
  const [ttsVoice, setTtsVoice] = useState<string>(() => localStorage.getItem('koko_tts_voice') || 'es-ES-AlvaroNeural');
  const [ttsRate, setTtsRate] = useState<number>(() => {
    const saved = localStorage.getItem('koko_tts_rate');
    return saved ? parseFloat(saved) : 1.0;
  });
  const [verbosity, setVerbosity] = useState<string>(() => localStorage.getItem('koko_verbosity') || 'concise');
  const [showFileVisualizer, setShowFileVisualizer] = useState<boolean>(() => localStorage.getItem('koko_show_transfer_visualizer') !== 'false');
  const [showActionPopup, setShowActionPopup] = useState<boolean>(() => localStorage.getItem('koko_action_visual_popup') !== 'false');
  const [availableVoices, setAvailableVoices] = useState<SpeechSynthesisVoice[]>([]);

  // History state
  const [history, setHistory] = useState<HistoryItem[]>(() => {
    try {
      const saved = localStorage.getItem('koko_quick_history');
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });

  // User Profile
  const [userName, setUserName] = useState<string>(() => localStorage.getItem('koko_user_name') || '');
  const [isFirstLaunch, setIsFirstLaunch] = useState<boolean>(() => !localStorage.getItem('koko_user_name'));
  const [namePromptInput, setNamePromptInput] = useState('');

  // Typewriter effect state for "Hola, [Nombre]"
  const [greetingTyped, setGreetingTyped] = useState('');
  const [isTypingGreeting, setIsTypingGreeting] = useState(true);

  const [animKey, setAnimKey] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const isClosingRef = useRef(false);
  // Synchronous guard against concurrent handleSubmit calls.
  // React state (loading) is async and cannot prevent double-fires.
  const submittingRef = useRef(false);
  // Currently playing HTML Audio element (EdgeTTS path) — cancelled on new request.
  const currentAudioRef = useRef<HTMLAudioElement | null>(null);
  // Promise-based TTS mutex — ensures only one speakText runs at a time.
  const speakMutexRef = useRef<Promise<void>>(Promise.resolve());
  const speakCancelRef = useRef<(() => void) | null>(null);

  // Typewriter animation trigger
  useEffect(() => {
    if (!userName) return;
    const fullText = `Hola, ${userName}`;
    setGreetingTyped('');
    setIsTypingGreeting(true);

    let charIdx = 0;
    const interval = setInterval(() => {
      charIdx++;
      setGreetingTyped(fullText.slice(0, charIdx));
      if (charIdx >= fullText.length) {
        clearInterval(interval);
        setIsTypingGreeting(false);
      }
    }, 45);

    return () => clearInterval(interval);
  }, [userName, animKey]);

  // Poll daemon connection every 3 seconds
  useEffect(() => {
    let isMounted = true;
    const checkStatus = async () => {
      const isOnline = await KokoApiService.ping();
      if (!isMounted) return;
      setDaemonOnline(isOnline);
      if (isOnline) {
        const status = await KokoApiService.getStatus();
        if (status && status.mode && isMounted) {
          setBackendMode(status.mode);
        }
      }
    };
    checkStatus();
    const interval = setInterval(checkStatus, 3000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  // Load available speech synthesis voices
  useEffect(() => {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      const loadVoices = () => {
        const voices = window.speechSynthesis.getVoices();
        setAvailableVoices(voices);
      };
      loadVoices();
      window.speechSynthesis.onvoiceschanged = loadVoices;
    }
  }, []);

  const stopSpeaking = useCallback(() => {
    if (speakCancelRef.current) {
      speakCancelRef.current();
      speakCancelRef.current = null;
    }
    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      currentAudioRef.current = null;
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setIsSpeaking(false);
  }, []);

  const hideWindow = useCallback(async () => {
    stopSpeaking();
    try {
      const { getCurrentWebviewWindow } = await import('@tauri-apps/api/webviewWindow');
      const appWindow = getCurrentWebviewWindow();
      await appWindow.hide();
    } catch (err) {
      console.warn('Could not hide Tauri window:', err);
    }
  }, [stopSpeaking]);

  const triggerClose = useCallback(() => {
    stopSpeaking();
    if (isClosingRef.current) return;
    isClosingRef.current = true;
    setIsClosing(true);
    setTimeout(() => {
      hideWindow();
      setIsClosing(false);
      isClosingRef.current = false;
    }, 260);
  }, [hideWindow, stopSpeaking]);

  // Setup Tauri lifecycle listeners
  useEffect(() => {
    inputRef.current?.focus();

    let unlistenShown: (() => void) | undefined;
    let unlistenClose: (() => void) | undefined;
    let unlistenFocus: (() => void) | undefined;

    const setupListeners = async () => {
      if (typeof window !== 'undefined' && (window as any).__TAURI__) {
        try {
          const { getCurrentWebviewWindow } = await import('@tauri-apps/api/webviewWindow');
          const appWindow = getCurrentWebviewWindow();

          unlistenShown = await appWindow.listen('quick-window-shown', () => {
            isClosingRef.current = false;
            setIsClosing(false);
            setAnimKey((prev) => prev + 1);
            setTimeout(() => {
              inputRef.current?.focus();
              inputRef.current?.select();
            }, 50);
          });

          unlistenClose = await appWindow.listen('quick-window-close-requested', () => {
            triggerClose();
          });

          unlistenFocus = await appWindow.onFocusChanged(({ payload: focused }) => {
            // Only react to focus GAIN, and only when we are NOT in the process
            // of closing. Resetting isClosingRef here would race with the
            // triggerClose() 260 ms timeout and cause the window to reappear.
            if (focused && !isClosingRef.current) {
              setAnimKey((prev) => prev + 1);
              setTimeout(() => {
                inputRef.current?.focus();
                inputRef.current?.select();
              }, 50);
            }
          });
        } catch {
          // ignore
        }
      }
    };

    setupListeners();

    return () => {
      unlistenShown?.();
      unlistenClose?.();
      unlistenFocus?.();
    };
  }, [triggerClose]);

  // Save history to localStorage
  useEffect(() => {
    try {
      localStorage.setItem('koko_quick_history', JSON.stringify(history.slice(0, 30)));
    } catch {
      // ignore
    }
  }, [history]);

  const speakText = useCallback(
    (textToSpeak: string) => {
      if (!textToSpeak) return;

      // ── Cancel any in-flight TTS immediately (synchronous path) ─────────────────
      if (speakCancelRef.current) {
        speakCancelRef.current();
        speakCancelRef.current = null;
      }
      if (currentAudioRef.current) {
        currentAudioRef.current.pause();
        currentAudioRef.current = null;
      }
      window.speechSynthesis?.cancel();

      // ── Chain on the mutex so calls are serialized ───────────────────────────
      speakMutexRef.current = speakMutexRef.current.then(async () => {
        let cancelled = false;
        speakCancelRef.current = () => { cancelled = true; };

        try {
          // ── EdgeTTS neural voice via backend daemon ────────────────────────
          if (isEdgeTtsVoice(ttsVoice) && daemonOnline) {
            try {
              setIsSpeaking(true);
              const audioUrl = await KokoApiService.synthesizeTts(textToSpeak, ttsVoice);
              if (cancelled || !audioUrl) return;
              await new Promise<void>((resolve) => {
                const audio = new Audio(audioUrl);
                audio.playbackRate = ttsRate;
                currentAudioRef.current = audio;
                audio.onended = () => { setIsSpeaking(false); URL.revokeObjectURL(audioUrl); if (currentAudioRef.current === audio) currentAudioRef.current = null; resolve(); };
                audio.onerror = () => { setIsSpeaking(false); URL.revokeObjectURL(audioUrl); if (currentAudioRef.current === audio) currentAudioRef.current = null; resolve(); };
                // Override cancel to also stop this audio
                speakCancelRef.current = () => { cancelled = true; audio.pause(); URL.revokeObjectURL(audioUrl); setIsSpeaking(false); resolve(); };
                audio.play().catch(resolve);
              });
              return;
            } catch (e) {
              if (cancelled) return;
              console.warn('[TTS] EdgeTTS failed, falling back to Web Speech API:', e);
              setIsSpeaking(false);
            }
          }

          if (cancelled) return;

          // ── Web Speech API fallback ───────────────────────────────────
          if (!('speechSynthesis' in window)) return;
          await new Promise<void>((resolve) => {
            const utterance = new SpeechSynthesisUtterance(textToSpeak);
            utterance.rate = ttsRate;
            utterance.lang = 'es-ES';
            const voices = window.speechSynthesis.getVoices();
            if (ttsVoice && ttsVoice !== 'default' && !isEdgeTtsVoice(ttsVoice)) {
              const matched = voices.find((v) => v.name === ttsVoice || v.voiceURI === ttsVoice);
              if (matched) utterance.voice = matched;
            } else if (!isEdgeTtsVoice(ttsVoice)) {
              const esVoice = voices.find((v) => v.lang.startsWith('es'));
              if (esVoice) utterance.voice = esVoice;
            }
            utterance.onstart = () => setIsSpeaking(true);
            utterance.onend = () => { setIsSpeaking(false); resolve(); };
            utterance.onerror = () => { setIsSpeaking(false); resolve(); };
            speakCancelRef.current = () => { cancelled = true; window.speechSynthesis?.cancel(); setIsSpeaking(false); resolve(); };
            window.speechSynthesis.speak(utterance);
          });
        } finally {
          if (speakCancelRef.current && !cancelled) speakCancelRef.current = null;
        }
      });
    },
    [ttsVoice, ttsRate, daemonOnline]
  );

  const handleSubmit = useCallback(
    async (textToSubmit?: string) => {
      const text = (textToSubmit !== undefined ? textToSubmit : query).trim();
      if (!text) return;

      // Synchronous ref guard prevents duplicate concurrent submissions
      // (React state updates are async and cannot block a second call
      // that arrives before setLoading(true) propagates).
      if (submittingRef.current) return;
      submittingRef.current = true;

      // If text was typed manually, stop voice listening to prevent
      // a concurrent handleSpeechResult → handleSubmit that duplicates TTS.
      if (textToSubmit === undefined) {
        setIsVoiceActive(false);
      }

      setLoading(true);
      setShowResultPanel(true);
      setActiveDrawer('none');
      setResponse(null);

      try {
        const res = await KokoApiService.processInput(text, verbosity);
        const finalResponseText =
          res.result_text || `Instrucción "${text}" completada con éxito.`;

        // Check for transfer data or synthesize from file operation intent classification
        let transferData = res.transfer;
        if (!transferData) {
          const tLower = text.toLowerCase();
          const isCopyQuery = /\b(copia|copiar|duplica|duplicar|clona|clonar|clone)\b/i.test(tLower);
          const isMoveQuery = /\b(mueve|mover|pasa|pasar|traslada|trasladar|move)\b/i.test(tLower);
          const isDeleteQuery = /\b(elimina|eliminar|borra|borrar|suprime|suprimir|delete)\b/i.test(tLower);
          const isRenameQuery = /\b(renombra|renombrar|cambia el nombre|cambiar el nombre|rename)\b/i.test(tLower);

          if (isCopyQuery || isMoveQuery || isDeleteQuery || isRenameQuery) {
            const fileMatch = text.match(/([a-zA-Z0-9_\.-]+\.[a-zA-Z0-9]{2,5})\b/i);
            const fileName = fileMatch ? fileMatch[1] : (text.split(' ')[1] || 'archivo_seleccionado');

            const folderMatch = text.match(/(?:a\s+la\s+carpeta|a\s+la|al\s+directorio|en\s+la\s+carpeta|de\s+la\s+carpeta|carpeta)\s+([a-zA-Z0-9À-ú_-]+)/i);
            const folderName = folderMatch ? folderMatch[1] : (isDeleteQuery ? 'Papelera' : 'Destino');

            transferData = {
              op: isDeleteQuery ? 'delete' : isRenameQuery ? 'rename' : isCopyQuery ? 'copy' : 'move',
              fileName: fileName,
              sourceFolder: 'Descargas',
              sourcePath: 'Descargas',
              destFolder: isDeleteQuery ? 'Papelera' : folderName,
              destPath: isDeleteQuery ? 'Papelera' : folderName,
              status: 'success',
            };
          }
        }

        // Trigger top-right separate screen window popup only for file transfers
        if (showFileVisualizer && transferData) {
          await triggerFileTransferToast(transferData, setBrowserFallbackTransfer);
        }

        const processedRes: ProcessInputResponse = {
          ...res,
          result_text: finalResponseText,
          transfer: transferData,
        };

        setResponse(processedRes);

        const newItem: HistoryItem = {
          id: Date.now().toString(),
          query: text,
          responseText: finalResponseText,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          status: 'ok',
        };

        setHistory((prev) => [newItem, ...prev.filter((item) => item.query !== text)]);
        speakText(finalResponseText);
      } catch (err) {
        // kokoApi.processInput handles errors internally and never throws in
        // normal operation. If we somehow reach here, log and show a simple
        // message WITHOUT calling speakText to avoid double TTS.
        console.error('[handleSubmit] Unexpected error:', err);
        const fallbackText = `No se pudo procesar "${text}". Revisa la conexión con el daemon.`;
        setResponse({ status: 'error', result_text: fallbackText });
      } finally {
        setLoading(false);
        submittingRef.current = false;
      }
    },
    [query, speakText, verbosity]
  );

  // Voice listener
  const handleSpeechResult = useCallback(
    (spokenText: string) => {
      if (spokenText && spokenText.trim()) {
        setQuery(spokenText);
        setIsVoiceActive(false);
        handleSubmit(spokenText);
      }
    },
    [handleSubmit]
  );

  const { isListening, transcript: sttTranscript, error: micError } = useMicAnalyser(
    isVoiceActive,
    handleSpeechResult
  );

  // Auto-deactivate voice mode if microphone permission fails
  useEffect(() => {
    if (micError && isVoiceActive) {
      setIsVoiceActive(false);
    }
  }, [micError, isVoiceActive]);

  // Trigger Screen Vision hiding Tauri window briefly so it's not in the screenshot
  const triggerScreenVision = useCallback(
    async (customPrompt?: string) => {
      const visionPrompt = customPrompt || query.trim() || 'Mira mi pantalla y dime qué ves';
      setQuery(visionPrompt);
      try {
        const { getCurrentWindow } = await import('@tauri-apps/api/window');
        const win = getCurrentWindow();
        await win.hide();
        await new Promise((r) => setTimeout(r, 90));
        await handleSubmit(visionPrompt);
        await win.show();
      } catch {
        await handleSubmit(visionPrompt);
      }
    },
    [query, handleSubmit]
  );

  // Global shortcut: Ctrl+Shift+S triggers screen vision analysis
  useEffect(() => {
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && (e.key === 'S' || e.key === 's')) {
        e.preventDefault();
        triggerScreenVision();
      }
    };
    window.addEventListener('keydown', onGlobalKeyDown);
    return () => window.removeEventListener('keydown', onGlobalKeyDown);
  }, [triggerScreenVision]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      handleSubmit();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      if (isSpeaking) {
        stopSpeaking();
        return;
      }
      if (activeDrawer !== 'none') {
        setActiveDrawer('none');
      } else if (showResultPanel) {
        setShowResultPanel(false);
      } else {
        triggerClose();
      }
    }
  };

  const copyToClipboard = async () => {
    if (response?.result_text) {
      try {
        await navigator.clipboard.writeText(response.result_text);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      } catch {
        // ignore
      }
    }
  };

  const clearHistory = () => {
    setHistory([]);
    try {
      localStorage.removeItem('koko_quick_history');
    } catch {
      // ignore
    }
  };

  const hasQuery = query.trim().length > 0;

  // Split greeting for typewriter effect with dynamic styled name
  const greetingPrefix = 'Hola, ';
  let dispPrefix = '';
  let dispName = '';
  if (greetingTyped.length <= greetingPrefix.length) {
    dispPrefix = greetingTyped;
  } else {
    dispPrefix = greetingPrefix;
    dispName = greetingTyped.slice(greetingPrefix.length);
  }

  return (
    <div className="quick-dock-viewport">
      <div key={animKey} className={`quick-dock-container ${isClosing ? 'is-closing' : ''}`}>
        <div className={`quick-dock-card theme-${dockTheme} depth-${frameDepth} ${hasQuery ? 'has-query' : ''} ${showResultPanel ? 'has-result' : ''}`}>
          
          {/* Top Center Status Line */}
          <div
            className={`quick-dock-status-line ${
              daemonOnline === true ? 'online' : daemonOnline === false ? 'offline' : 'connecting'
            }`}
            title={
              daemonOnline === true
                ? `Servicio conectado (${backendMode})`
                : daemonOnline === false
                ? 'Servicio desconectado'
                : 'Conectando...'
            }
          />

          {/* FIRST-TIME NAME ONBOARDING OVERLAY */}
          {isFirstLaunch && (
            <div className="quick-dock-onboarding">
              <div className="onboarding-card">
                <span className="onboarding-badge">Configuración Inicial</span>
                <h3 className="onboarding-title">¡Te damos la bienvenida!</h3>
                <p className="onboarding-subtitle">¿Cómo te gustaría que te llame tu asistente?</p>
                <form
                  className="onboarding-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const chosen = namePromptInput.trim() || 'Usuario';
                    setUserName(chosen);
                    localStorage.setItem('koko_user_name', chosen);
                    setIsFirstLaunch(false);
                  }}
                >
                  <input
                    type="text"
                    className="onboarding-input"
                    placeholder="Escribe tu nombre (ej. Luis)"
                    value={namePromptInput}
                    onChange={(e) => setNamePromptInput(e.target.value)}
                    autoFocus
                  />
                  <button type="submit" className="onboarding-submit-btn" disabled={!namePromptInput.trim()}>
                    Comenzar
                  </button>
                </form>
              </div>
            </div>
          )}

          {/* HEADER ROW */}
          <div className="quick-dock-header">
            {/* Left: Classy Editorial Greeting with Typewriter */}
            <div
              className="quick-dock-greeting"
              onClick={() => setActiveDrawer(activeDrawer === 'settings' ? 'none' : 'settings')}
              title="Haz clic para editar tu nombre en ajustes"
            >
              <span className="greeting-classy">
                {dispPrefix}
                {dispName && <span className="greeting-name">{dispName}</span>}
                {isTypingGreeting && <span className="typewriter-cursor">|</span>}
              </span>
            </div>

            {/* Right: Actions (History, Settings, Voice, Close) */}
            <div className="quick-dock-header-actions">
              <button
                className={`quick-dock-icon-btn ${activeDrawer === 'history' ? 'active' : ''}`}
                onClick={() => setActiveDrawer(activeDrawer === 'history' ? 'none' : 'history')}
                title="Historial de comandos"
              >
                <HistoryIcon size={16} />
                {history.length > 0 && <span className="badge-count">{history.length}</span>}
              </button>

              <button
                className={`quick-dock-icon-btn ${activeDrawer === 'settings' ? 'active' : ''}`}
                onClick={() => setActiveDrawer(activeDrawer === 'settings' ? 'none' : 'settings')}
                title="Ajustes rápidos"
              >
                <SettingsIcon size={16} />
              </button>

              <button
                className="quick-dock-vision-badge"
                onClick={() => triggerScreenVision()}
                title="Analizar mi pantalla con IA (Ctrl+Shift+S)"
              >
                <Eye size={16} />
              </button>

              <button
                className={`quick-dock-mic-badge ${isVoiceActive || isListening ? 'active' : ''}`}
                onClick={() => setIsVoiceActive(!isVoiceActive)}
                title={isVoiceActive ? 'Detener micrófono' : 'Activar voz'}
              >
                <Mic size={17} />
              </button>

              <button
                className="quick-dock-close-badge"
                onClick={triggerClose}
                title="Minimizar (Esc)"
              >
                <X size={15} />
              </button>
            </div>
          </div>

          {/* MAIN INPUT BAR CAPSULE */}
          <div className={`quick-dock-input-capsule ${hasQuery ? 'is-typing' : ''} ${isVoiceActive ? 'is-listening' : ''}`}>
            {loading ? (
              <RefreshCw size={17} className="spin-icon" style={{ color: 'var(--accent-lime, #84CC16)' }} />
            ) : isVoiceActive || isListening ? (
              <div className="voice-wave-indicator">
                <span /><span /><span /><span />
              </div>
            ) : (
              <Search size={17} className="quick-dock-input-icon" />
            )}

            <input
              ref={inputRef}
              type="text"
              className="quick-dock-input"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                isListening
                  ? 'Escuchando tu voz...'
                  : 'Pregúntame algo o escribe un comando...'
              }
              disabled={loading}
            />

            {hasQuery && (
              <button
                className="quick-dock-clear-btn"
                onClick={() => {
                  setQuery('');
                  inputRef.current?.focus();
                }}
                title="Borrar texto"
              >
                <X size={14} />
              </button>
            )}

            <button
              className={`quick-dock-send-btn ${hasQuery ? 'has-text' : ''}`}
              onClick={() => handleSubmit()}
              disabled={loading || !query.trim()}
              title="Enviar comando (Enter)"
            >
              <Send size={15} />
            </button>
          </div>

          {/* MIC ERROR BANNER */}
          {micError && isVoiceActive === false && (
            <div className="quick-dock-mic-error-banner">
              <Mic size={13} />
              <span>{micError}</span>
            </div>
          )}

          {activeDrawer === 'history' && (
            <div className="quick-dock-drawer-panel">
              <div className="drawer-header">
                <span className="drawer-title">
                  <HistoryIcon size={14} /> Historial reciente
                </span>
                {history.length > 0 && (
                  <button className="drawer-sub-btn" onClick={clearHistory}>
                    <Trash2 size={12} /> Borrar todo
                  </button>
                )}
              </div>
              <div className="drawer-body history-list">
                {history.length === 0 ? (
                  <div className="drawer-empty">No hay comandos registrados en el historial</div>
                ) : (
                  history.map((item) => (
                    <div
                      key={item.id}
                      className="history-row"
                      onClick={() => {
                        setQuery(item.query);
                        setResponse({ status: item.status, result_text: item.responseText });
                        setShowResultPanel(true);
                        setActiveDrawer('none');
                      }}
                    >
                      <div className="history-query-text">
                        <Mic size={13} style={{ color: 'var(--accent-lime, #84CC16)', flexShrink: 0 }} />
                        <span className="history-text-val">{item.query}</span>
                      </div>
                      <div className="history-meta">
                        <span className="history-time">{item.timestamp}</span>
                        <ChevronRight size={14} className="history-arrow" />
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {/* EXPANDABLE DRAWER: SETTINGS */}
          {activeDrawer === 'settings' && (
            <div className="quick-dock-drawer-panel">
              <div className="drawer-header">
                <span className="drawer-title">
                  <Sliders size={14} /> Configuración de Koko
                </span>
                <span className="drawer-sub-badge">v2.0</span>
              </div>
              <div className="drawer-body settings-form">
                {/* User Profile Name */}
                <div className="setting-group">
                  <label className="setting-label">
                    <User size={14} /> Tu Nombre de Usuario
                  </label>
                  <input
                    type="text"
                    className="setting-select"
                    placeholder="Tu nombre (ej. Luis)"
                    value={userName}
                    onChange={(e) => {
                      const val = e.target.value;
                      setUserName(val);
                      localStorage.setItem('koko_user_name', val);
                    }}
                  />
                </div>

                {/* Theme / Background Material */}
                <div className="setting-group">
                  <label className="setting-label">
                    <Palette size={14} /> Estilo de Fondo & Marco
                  </label>
                  <select
                    className="setting-select"
                    value={dockTheme}
                    onChange={(e) => {
                      const t = e.target.value;
                      setDockTheme(t);
                      localStorage.setItem('koko_dock_theme', t);
                    }}
                  >
                    <option value="alabaster">Alabastro Studio (Cálido y Elegante)</option>
                    <option value="obsidian">Obsidiana Profunda (Dark Glass)</option>
                    <option value="aurora">Aurora Cyber (Neón Translúcido)</option>
                    <option value="midnight">Medianoche Velvet (Azul Profundo)</option>
                    <option value="monochrome">Monocromo Minimal (Alto Contraste)</option>
                  </select>
                </div>

                {/* Frame Depth */}
                <div className="setting-group">
                  <label className="setting-label">
                    <Layers size={14} /> Profundidad y Relieve del Marco
                  </label>
                  <select
                    className="setting-select"
                    value={frameDepth}
                    onChange={(e) => {
                      const d = e.target.value;
                      setFrameDepth(d);
                      localStorage.setItem('koko_dock_depth', d);
                    }}
                  >
                    <option value="deep">3D Esculpido con Relieve (Máxima Profundidad)</option>
                    <option value="glassmorphism">Cristal Esmerilado (Efecto Glass)</option>
                    <option value="subtle">Borde Fino y Sutil (Elegante)</option>
                  </select>
                </div>

                {/* Voice Selection */}
                <div className="setting-group">
                  <label className="setting-label">
                    <Volume2 size={14} /> Voz del Asistente (TTS)
                  </label>
                  <select
                    className="setting-select"
                    value={ttsVoice}
                    onChange={(e) => {
                      const v = e.target.value;
                      setTtsVoice(v);
                      localStorage.setItem('koko_tts_voice', v);
                    }}
                  >
                    <optgroup label="🤖 Voces Estilo JARVIS (Iron Man)">
                      <option value="en-GB-RyanNeural">JARVIS (British Ryan - Paul Bettany Style)</option>
                      <option value="en-GB-ThomasNeural">JARVIS (Deep British Thomas - Butler Style)</option>
                      <option value="en-US-BrianMultilingualNeural">JARVIS (Multilingüe Brian - Español / Inglés)</option>
                      <option value="es-ES-AlvaroNeural">JARVIS (Español Álvaro - Formal & Seguro)</option>
                    </optgroup>
                    <optgroup label="Voces Neurales Adicionales">
                      <option value="es-ES-ElviraNeural">Elvira (Español España - Femenino)</option>
                      <option value="es-MX-DaliaNeural">Dalia (Español México - Femenino)</option>
                      <option value="es-AR-ElenaNeural">Elena (Español Argentina - Femenino)</option>
                      <option value="en-US-ChristopherNeural">Christopher (Inglés US - Masculino)</option>
                    </optgroup>
                    <optgroup label="Voces del Sistema Local">
                      {availableVoices.map((v) => (
                        <option key={v.name} value={v.name}>
                          {v.name} ({v.lang})
                        </option>
                      ))}
                      {availableVoices.length === 0 && (
                        <option value="default">Voz por defecto del sistema</option>
                      )}
                    </optgroup>
                  </select>
                </div>

                {/* Speech Rate */}
                <div className="setting-group">
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <label className="setting-label">
                      <Radio size={14} /> Velocidad de lectura
                    </label>
                    <span style={{ fontSize: 11, color: '#6B7280', fontWeight: 600 }}>{ttsRate}x</span>
                  </div>
                  <input
                    type="range"
                    min="0.75"
                    max="1.5"
                    step="0.05"
                    value={ttsRate}
                    onChange={(e) => {
                      const r = parseFloat(e.target.value);
                      setTtsRate(r);
                      localStorage.setItem('koko_tts_rate', r.toString());
                    }}
                    className="setting-range"
                  />
                </div>

                {/* Verbosity */}
                <div className="setting-group">
                  <label className="setting-label">
                    <Cpu size={14} /> Modo de Respuesta
                  </label>
                  <select
                    className="setting-select"
                    value={verbosity}
                    onChange={(e) => {
                      const vb = e.target.value;
                      setVerbosity(vb);
                      localStorage.setItem('koko_verbosity', vb);
                    }}
                  >
                    <option value="concise">Concisa (Ideal para voz - 1 a 2 frases)</option>
                    <option value="detailed">Detallada / Explicativa</option>
                  </select>
                </div>

                {/* File Transfer Visualizer Popup Toggle */}
                <div className="setting-group">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <label className="setting-label" style={{ marginBottom: 0 }}>
                      <FolderLock size={14} /> Popup de Archivos (Superior Derecha)
                    </label>
                    <input
                      type="checkbox"
                      checked={showFileVisualizer}
                      onChange={(e) => {
                        const val = e.target.checked;
                        setShowFileVisualizer(val);
                        localStorage.setItem('koko_show_transfer_visualizer', val.toString());
                      }}
                      style={{ cursor: 'pointer', width: 16, height: 16, accentColor: 'var(--accent-lime, #84CC16)' }}
                    />
                  </div>
                  <p style={{ fontSize: 11, color: '#9CA3AF', margin: '4px 0 8px 0', lineHeight: 1.4 }}>
                    Abre una ventana animada independiente en la esquina superior derecha al mover, copiar o eliminar archivos.
                  </p>

                  <button
                    type="button"
                    className="drawer-sub-btn"
                    style={{
                      background: 'rgba(132, 204, 22, 0.14)',
                      color: '#65A30D',
                      border: '1px solid rgba(132, 204, 22, 0.35)',
                      padding: '8px 12px',
                      borderRadius: 8,
                      fontSize: 11,
                      fontWeight: 700,
                      cursor: 'pointer',
                      width: '100%',
                      justifyContent: 'center',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6
                    }}
                    onClick={async () => {
                      const demoTransfer: FileTransferData = {
                        op: 'copy',
                        fileName: 'boceto_asistente.png',
                        sourceFolder: 'Descargas',
                        sourcePath: 'C:\\Users\\Usuario\\Downloads\\boceto_asistente.png',
                        destFolder: 'Proyectos',
                        destPath: 'C:\\Users\\Usuario\\Documents\\Proyectos\\boceto_asistente.png',
                        sizeBytes: 1845000,
                        status: 'success',
                      };

                      await triggerFileTransferToast(demoTransfer, setBrowserFallbackTransfer);
                    }}
                  >
                    <Sparkles size={13} />
                    <span>📁 Probar Ventana de Archivos (Demo)</span>
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* EXPANDABLE RESULT PANEL */}
          {showResultPanel && (
            <div className="quick-dock-result-panel">
              <div className="quick-dock-result-header">
                <span className="quick-dock-result-title">
                  <CornerDownRight size={13} className="result-arrow-icon" /> Respuesta
                </span>
                <button
                  className="quick-dock-action-btn-sm"
                  onClick={() => {
                    setShowResultPanel(false);
                    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
                  }}
                  title="Cerrar resultado"
                >
                  <X size={13} />
                </button>
              </div>

              {loading ? (
                <div className="loading-container">
                  <div className="quick-dock-loading-shimmer" style={{ width: '85%' }} />
                  <div className="quick-dock-loading-shimmer" style={{ width: '65%' }} />
                </div>
              ) : (
                <>
                  <div className="quick-dock-result-text">
                    {response?.result_text || 'Comando ejecutado con éxito.'}
                  </div>

                  <div className="quick-dock-result-actions">
                    <button className="quick-dock-action-btn" onClick={copyToClipboard}>
                      {copied ? <Check size={13} color="#10B981" /> : <Copy size={13} />}
                      <span>{copied ? 'Copiado' : 'Copiar'}</span>
                    </button>

                    <button
                      className={`quick-dock-action-btn ${isSpeaking ? 'speaking-active' : ''}`}
                      onClick={() => {
                        if (isSpeaking) {
                          stopSpeaking();
                        } else {
                          speakText(response?.result_text || '');
                        }
                      }}
                      title={isSpeaking ? 'Detener voz (Esc)' : 'Escuchar respuesta'}
                    >
                      {isSpeaking ? <VolumeX size={13} style={{ color: '#EF4444' }} /> : <Volume2 size={13} />}
                      <span>{isSpeaking ? 'Detener voz' : 'Escuchar'}</span>
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {/* SUGGESTIONS / RECENT PILLS ROW */}
          {!showResultPanel && activeDrawer === 'none' && (
            <div className="quick-dock-footer-row">
              <div className="suggestion-chips-wrapper">
                {QUICK_SUGGESTIONS.map((sug, idx) => {
                  const Icon = sug.icon;
                  return (
                    <button
                      key={idx}
                      className="suggestion-chip"
                      onClick={() => {
                        setQuery(sug.text);
                        handleSubmit(sug.text);
                      }}
                    >
                      <Icon size={13} className="chip-icon" />
                      <span className="chip-text">{sug.text}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

        </div>
      </div>

      {/* BROWSER DEV FALLBACK TOAST OVERLAY */}
      {browserFallbackTransfer && (
        <div style={{ position: 'fixed', top: 18, right: 18, zIndex: 99999, width: 420, maxWidth: 'calc(100vw - 36px)' }}>
          <FileTransferVisualizer transfer={browserFallbackTransfer} onClose={() => setBrowserFallbackTransfer(null)} />
        </div>
      )}
    </div>
  );
}
