import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Mic,
  MicOff,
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
  Zap,
  PlayCircle,
  Plus,
  Edit2,
  RotateCcw,
  MessageSquare,
  Gamepad2,
  Puzzle,
  Power,
  Brain,
  Bookmark,
  Command,
  Users,
  Globe
} from 'lucide-react';
import { KokoApiService, ProcessInputResponse, isEdgeTtsVoice, FileTransferData, MacroData, SessionItem, YouTubeEmbedData, UserProfile } from '../services/kokoApi';
import { useMicAnalyser } from '../hooks/useMicAnalyser';
import { FileTransferVisualizer } from './FileTransferVisualizer';
import { ExtensionsDrawer } from './ExtensionsDrawer';
import { FormattedResultText } from './FormattedResultText';
import { YouTubeEmbedModal } from './YouTubeEmbedModal';
import './QuickQueryModal.css';


interface HistoryItem {
  id: string;
  query: string;
  responseText: string;
  timestamp: string;
  status: 'ok' | 'error';
}

const QUICK_SUGGESTIONS = [
  { icon: Sparkles, text: 'Resume lo que tengo en pantalla' },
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
  const [activeDrawer, setActiveDrawer] = useState<'none' | 'sessions' | 'history' | 'settings' | 'extensions'>('none');
  const [enabledExtCount, setEnabledExtCount] = useState<number>(0);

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
  const [isTtsMuted, setIsTtsMuted] = useState<boolean>(() => localStorage.getItem('koko_tts_muted') === 'true');
  const [youtubeEmbedData, setYoutubeEmbedData] = useState<YouTubeEmbedData | null>(null);
  const activeAbortControllerRef = useRef<AbortController | null>(null);
  const [verbosity, setVerbosity] = useState<string>(() => localStorage.getItem('koko_verbosity') || 'concise');
  const [showFileVisualizer, setShowFileVisualizer] = useState<boolean>(() => localStorage.getItem('koko_show_transfer_visualizer') !== 'false');
  const [showActionPopup, setShowActionPopup] = useState<boolean>(() => localStorage.getItem('koko_action_visual_popup') !== 'false');
  const [ultraMode, setUltraMode] = useState<boolean>(false);
  const [autoUltra, setAutoUltra] = useState<boolean>(true);
  const [gamingMode, setGamingMode] = useState<boolean>(false);
  const [sttModelGaming, setSttModelGaming] = useState<string>(() => localStorage.getItem('koko_stt_model_gaming') || 'small');
  const [wakewordMode, setWakewordMode] = useState<boolean>(false);
  const [macros, setMacros] = useState<MacroData[]>([]);
  const [showAddMacro, setShowAddMacro] = useState<boolean>(false);
  const [editingMacroName, setEditingMacroName] = useState<string | null>(null);
  const [newMacroName, setNewMacroName] = useState<string>('');
  const [newMacroTriggers, setNewMacroTriggers] = useState<string>('');
  const [newMacroCommands, setNewMacroCommands] = useState<string>('');
  const [availableVoices, setAvailableVoices] = useState<SpeechSynthesisVoice[]>([]);

  // Settings tabs & Core Memory (Persistent instructions remembered across sessions)
  const [settingsTab, setSettingsTab] = useState<'general' | 'audio' | 'ai' | 'profiles' | 'macros'>('general');
  const [coreMemory, setCoreMemory] = useState<string>(() => localStorage.getItem('koko_core_memory') || '');
  const [savingMemory, setSavingMemory] = useState<boolean>(false);
  const [memorySavedToast, setMemorySavedToast] = useState<boolean>(false);

  // Global Toggle Hotkey State
  const [toggleHotkey, setToggleHotkey] = useState<string>(() => localStorage.getItem('koko_toggle_hotkey') || 'Ctrl+Shift+K');

  // STT / Assistant Language State
  const [sttLanguage, setSttLanguage] = useState<string>(() => localStorage.getItem('koko_stt_language') || 'es');

  const handleUpdateLanguage = async (newLang: string) => {
    setSttLanguage(newLang);
    localStorage.setItem('koko_stt_language', newLang);
    window.dispatchEvent(new CustomEvent('koko_stt_language_changed', { detail: newLang }));
    await KokoApiService.updateAssistantConfig({ language: newLang });
  };

  const handleUpdateToggleHotkey = async (hotkey: string) => {
    setToggleHotkey(hotkey);
    localStorage.setItem('koko_toggle_hotkey', hotkey);
    try {
      const { invoke } = await import('@tauri-apps/api/core');
      await invoke('register_toggle_hotkey', { hotkey });
    } catch {
      // Browser dev environment fallback
    }
  };

  // AI Profiles / Instances State
  const [profiles, setProfiles] = useState<UserProfile[]>([]);
  const [activeProfile, setActiveProfile] = useState<UserProfile | null>(null);
  const [editingProfileId, setEditingProfileId] = useState<string | null>(null);
  const [showAddProfile, setShowAddProfile] = useState<boolean>(false);
  const [profileForm, setProfileForm] = useState<Partial<UserProfile>>({
    name: '',
    icon: 'user',
    description: '',
    system_prompt: '',
    voice_id: 'es-ES-ElviraNeural',
    voice_rate: 1.0,
    verbosity: 'concise',
    ultra_mode: false,
    core_memory: '',
    active_extensions: ['email', 'youtube', 'weather', 'music'],
  });

  const handleSwitchProfile = async (profileId: string) => {
    const updated = await KokoApiService.setActiveProfile(profileId);
    if (updated) {
      setActiveProfile(updated);
      if (updated.voice_id) {
        setTtsVoice(updated.voice_id);
        localStorage.setItem('koko_tts_voice', updated.voice_id);
      }
      if (updated.voice_rate !== undefined) {
        setTtsRate(updated.voice_rate);
        localStorage.setItem('koko_tts_rate', updated.voice_rate.toString());
      }
      if (updated.verbosity) {
        setVerbosity(updated.verbosity);
        localStorage.setItem('koko_verbosity', updated.verbosity);
      }
      if (updated.core_memory !== undefined) {
        setCoreMemory(updated.core_memory);
      }
      // Refresh list
      const res = await KokoApiService.getProfiles();
      if (res.profiles) setProfiles(res.profiles);
    }
  };

  // Wakewords state
  const [wakewords, setWakewords] = useState<string[]>(['koko', 'oye koko', 'hey koko', 'asistente']);
  const [newWakewordInput, setNewWakewordInput] = useState<string>('');
  const [calibratingMic, setCalibratingMic] = useState<boolean>(false);
  const [calibrationFeedback, setCalibrationFeedback] = useState<string | null>(null);

  // History state
  const [history, setHistory] = useState<HistoryItem[]>(() => {
    try {
      const saved = localStorage.getItem('koko_quick_history');
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });

  // Sessions state (Multi-turn conversations)
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [historyTab, setHistoryTab] = useState<'sessions' | 'commands'>('sessions');

  // User Profile
  const [userName, setUserName] = useState<string>(() => localStorage.getItem('koko_user_name') || '');
  const [isFirstLaunch, setIsFirstLaunch] = useState<boolean>(() => !localStorage.getItem('koko_user_name'));
  const [namePromptInput, setNamePromptInput] = useState('');

  // Typewriter effect state for "Hola, [Nombre]"
  const [greetingTyped, setGreetingTyped] = useState('');
  const [isTypingGreeting, setIsTypingGreeting] = useState(true);

  const [animKey, setAnimKey] = useState(0);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const isClosingRef = useRef(false);
  // Synchronous guard against concurrent handleSubmit calls.
  // React state (loading) is async and cannot prevent double-fires.
  const submittingRef = useRef(false);
  // Currently playing HTML Audio element (EdgeTTS path) — cancelled on new request.
  const currentAudioRef = useRef<HTMLAudioElement | null>(null);
  // Promise-based TTS mutex — ensures only one speakText runs at a time.
  const speakMutexRef = useRef<Promise<void>>(Promise.resolve());
  const speakCancelRef = useRef<(() => void) | null>(null);
  const [listeningByWakeword, setListeningByWakeword] = useState<boolean>(false);
  const lastHandledVoiceEventId = useRef<number>(0);
  const [audioTelemetry, setAudioTelemetry] = useState<{ live_rms?: number; ambient_rms?: number; threshold?: number; is_speaking?: boolean } | null>(null);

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

  const updateExtCount = useCallback(async () => {
    try {
      const exts = await KokoApiService.listExtensions();
      if (exts) {
        setEnabledExtCount(exts.filter((e) => e.enabled).length);
      }
    } catch {
      // ignore
    }
  }, []);

  // Status check & Voice event live polling
  useEffect(() => {
    let isMounted = true;
    let tick = 0;
    const checkStatus = async () => {
      const isOnline = await KokoApiService.ping();
      if (!isMounted) return;
      setDaemonOnline(isOnline);
      if (isOnline) {
        tick++;
        if (tick % 5 === 1) {
          updateExtCount();
        }
        const status = await KokoApiService.getStatus();
        if (status && isMounted) {
          if (status.mode) setBackendMode(status.mode);
          if (status.language) setSttLanguage(status.language);
          if (status.ultra_mode !== undefined) setUltraMode(status.ultra_mode);
          if (status.auto_ultra !== undefined) setAutoUltra(status.auto_ultra);
          if (status.gaming_mode !== undefined) setGamingMode(status.gaming_mode);
          if (status.stt_model_gaming) setSttModelGaming(status.stt_model_gaming);
          if (status.wakeword_mode !== undefined) setWakewordMode(status.wakeword_mode);
          if (status.macros) setMacros(status.macros);
          if (status.audio_telemetry) setAudioTelemetry(status.audio_telemetry);
          if (status.core_memory !== undefined && !coreMemory) {
            setCoreMemory(status.core_memory);
          }
          if (status.profiles && status.profiles.length > 0) {
            setProfiles(status.profiles);
          }
          if (status.active_profile) {
            setActiveProfile(status.active_profile);
          }

          // Handle live voice events from background continuous listening
          const ev = status.last_voice_event;
          if (ev && typeof ev.id === 'number' && ev.id > lastHandledVoiceEventId.current) {
            lastHandledVoiceEventId.current = ev.id;
            if (ev.type === 'wakeword_detected') {
              setListeningByWakeword(true);
              setQuery('');
            } else if (ev.type === 'query_thinking') {
              setListeningByWakeword(false);
              if (ev.query) setQuery(ev.query);
              setLoading(true);
              setShowResultPanel(true);
              setResponse(null);
            } else if (ev.type === 'query_processed') {
              setListeningByWakeword(false);
              setLoading(false);
              if (ev.query) setQuery(ev.query);
              if (ev.result_text) {
                const finalRes: ProcessInputResponse = {
                  status: ev.success !== false ? 'ok' : 'error',
                  result_text: ev.result_text,
                  transfer: ev.transfer,
                  youtubeEmbed: ev.youtube_embed,
                };
                setResponse(finalRes);
                setShowResultPanel(true);
                if (ev.youtube_embed) {
                  setYoutubeEmbedData(ev.youtube_embed);
                }

                // Add to history and refresh conversation sessions in real time
                const newItem: HistoryItem = {
                  id: Date.now().toString(),
                  query: ev.query || 'Comando por voz',
                  responseText: ev.result_text,
                  timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
                  status: ev.success !== false ? 'ok' : 'error',
                };
                setHistory((prev) => [newItem, ...prev.filter((item) => item.query !== ev.query)]);

                KokoApiService.getSessions().then((s) => {
                  if (s && s.sessions) setSessions(s.sessions);
                  if (s && s.activeSessionId) setActiveSessionId(s.activeSessionId);
                });
              }
            }
          }
        }
      }
    };
    checkStatus();
    const interval = setInterval(checkStatus, 200);
    const onFocus = () => checkStatus();
    window.addEventListener('focus', onFocus);
    return () => {
      isMounted = false;
      clearInterval(interval);
      window.removeEventListener('focus', onFocus);
    };
  }, [updateExtCount]);

  // Refresh macros when settings drawer opens
  useEffect(() => {
    if (activeDrawer === 'settings') {
      KokoApiService.getMacros().then((m) => {
        if (m && m.length > 0) setMacros(m);
      });
      KokoApiService.getStatus().then((st) => {
        if (st.language) {
          setSttLanguage(st.language);
          localStorage.setItem('koko_stt_language', st.language);
        }
        if (st.profiles && st.profiles.length > 0) setProfiles(st.profiles);
        if (st.active_profile) setActiveProfile(st.active_profile);
      });
      KokoApiService.getProfiles().then((res) => {
        if (res.profiles) setProfiles(res.profiles);
        if (res.active_profile) setActiveProfile(res.active_profile);
      });
    }
  }, [activeDrawer]);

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
    KokoApiService.stopAudio();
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
    let unlistenStop: (() => void) | undefined;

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

          unlistenStop = await appWindow.listen('stop-speech', () => {
            stopSpeaking();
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
      unlistenStop?.();
    };
  }, [triggerClose, stopSpeaking]);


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
      if (!textToSpeak || isTtsMuted || localStorage.getItem('koko_tts_muted') === 'true') return;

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
    [ttsVoice, ttsRate, isTtsMuted, daemonOnline]
  );

  const handleSaveCoreMemory = useCallback(async () => {
    setSavingMemory(true);
    try {
      await KokoApiService.updateCoreMemory(coreMemory);
      setMemorySavedToast(true);
      setTimeout(() => setMemorySavedToast(false), 2500);
    } finally {
      setSavingMemory(false);
    }
  }, [coreMemory]);

  const handleCancelActive = useCallback(async () => {
    try {
      await KokoApiService.cancelQuery();
    } catch {
      // ignore
    }
    if (activeAbortControllerRef.current) {
      activeAbortControllerRef.current.abort();
      activeAbortControllerRef.current = null;
    }
    submittingRef.current = false;
    setLoading(false);
    stopSpeaking();
    setResponse({ status: 'ok', result_text: 'Comando cancelado por el usuario.' });
  }, [stopSpeaking]);

  const handleSubmit = useCallback(
    async (textToSubmit?: string) => {
      const text = (textToSubmit !== undefined ? textToSubmit : query).trim();
      if (!text) return;

      // Synchronous ref guard prevents duplicate concurrent submissions
      if (submittingRef.current) return;
      submittingRef.current = true;

      if (textToSubmit === undefined) {
        setIsVoiceActive(false);
      }

      setLoading(true);
      setShowResultPanel(true);
      setActiveDrawer('none');
      setResponse(null);
      setYoutubeEmbedData(null);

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

        // Check for YouTube Embed payload
        const ytData = res.youtubeEmbed || ((res.data as any)?.youtube_embed as YouTubeEmbedData) || null;
        if (ytData) {
          setYoutubeEmbedData(ytData);
          setShowResultPanel(true);
        }

        const processedRes: ProcessInputResponse = {
          ...res,
          result_text: finalResponseText,
          transfer: transferData,
          youtubeEmbed: ytData || undefined,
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

        // Check if this response was a profile switch or hangup
        const profileData = (res.data?.active_profile || (res.data?.action === 'profile_switch' && res.data?.active_profile) || (res.data?.action === 'hangup' && res.data?.active_profile)) as UserProfile | undefined;
        if (profileData) {
          setActiveProfile(profileData);
          if (profileData.voice_id) {
            setTtsVoice(profileData.voice_id);
            localStorage.setItem('koko_tts_voice', profileData.voice_id);
          }
          if (profileData.voice_rate !== undefined) {
            setTtsRate(profileData.voice_rate);
            localStorage.setItem('koko_tts_rate', profileData.voice_rate.toString());
          }
          if (profileData.verbosity) {
            setVerbosity(profileData.verbosity);
            localStorage.setItem('koko_verbosity', profileData.verbosity);
          }
          if (profileData.core_memory !== undefined) {
            setCoreMemory(profileData.core_memory);
          }
          if (profileData.ultra_mode !== undefined) {
            setUltraMode(profileData.ultra_mode);
          }
          const profRes = await KokoApiService.getProfiles();
          if (profRes.profiles) setProfiles(profRes.profiles);
        }

        // Check if this response requested to close / exit Koko Assistant executable
        const isCloseCmd =
          res.data?.action === 'close_assistant' ||
          res.data?.target === 'koko' ||
          (res as any).intent === 'system_action' && ((res as any).data?.target === 'koko' || (res as any).parameters?.target === 'koko');

        if (isCloseCmd) {
          setTimeout(async () => {
            try {
              const { invoke } = await import('@tauri-apps/api/core');
              await invoke('exit_app');
            } catch {
              window.close();
            }
          }, 1400);
        }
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

  // Auto-resize input textarea to allow viewing full multi-line query comfortably
  useEffect(() => {
    if (inputRef.current) {
      inputRef.current.style.height = 'auto';
      const scrollH = inputRef.current.scrollHeight;
      inputRef.current.style.height = `${Math.min(Math.max(scrollH, 24), 220)}px`;
    }
  }, [query, sttTranscript, isVoiceActive]);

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

  // Global keyboard shortcuts:
  // - Ctrl+Shift+S: Analyze screen with vision AI
  // - Escape / Ctrl+Shift+X / Ctrl+Alt+S: Stop speaking immediately
  useEffect(() => {
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      // 1. Screen Vision trigger
      if (e.ctrlKey && e.shiftKey && (e.key === 'S' || e.key === 's')) {
        e.preventDefault();
        triggerScreenVision();
        return;
      }

      // 2. Stop voice shortcut (Escape when speaking, or Ctrl+Shift+X / Ctrl+Alt+S anytime)
      const isExplicitStopVoice =
        (e.ctrlKey && e.shiftKey && (e.key === 'X' || e.key === 'x')) ||
        (e.ctrlKey && e.altKey && (e.key === 'S' || e.key === 's'));

      if (isExplicitStopVoice || (e.key === 'Escape' && isSpeaking)) {
        if (isSpeaking) {
          e.preventDefault();
          e.stopPropagation();
          stopSpeaking();
        }
      }
    };
    window.addEventListener('keydown', onGlobalKeyDown, true);
    return () => window.removeEventListener('keydown', onGlobalKeyDown, true);
  }, [triggerScreenVision, stopSpeaking, isSpeaking]);


  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (inputRef.current) {
        inputRef.current.style.height = 'auto';
      }
      handleSubmit();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      if (loading) {
        handleCancelActive();
        return;
      }
      if (isSpeaking) {
        stopSpeaking();
        return;
      }
      if (youtubeEmbedData) {
        setYoutubeEmbedData(null);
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

  const fetchSessions = useCallback(async () => {
    try {
      const res = await KokoApiService.getSessions();
      setSessions(res.sessions || []);
      if (res.activeSessionId) {
        setActiveSessionId(res.activeSessionId);
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    fetchSessions();
  }, [fetchSessions]);

  useEffect(() => {
    if (activeDrawer === 'sessions' || activeDrawer === 'history') {
      fetchSessions();
    }
  }, [activeDrawer, fetchSessions]);

  const handleCreateNewSession = async () => {
    const res = await KokoApiService.createSession();
    if (res.success) {
      if (res.sessionId) setActiveSessionId(res.sessionId);
      await fetchSessions();
      setResponse({ status: 'ok', result_text: 'Nueva sesión de conversación iniciada.' });
      setShowResultPanel(true);
      setActiveDrawer('none');
    }
  };

  const handleRestoreSession = async (sessionId: string) => {
    const res = await KokoApiService.restoreSession(sessionId);
    if (res.success) {
      setActiveSessionId(sessionId);
      await fetchSessions();
      setResponse({
        status: 'ok',
        result_text: `Sesión '${res.session?.title || sessionId}' restaurada con éxito.`
      });
      setShowResultPanel(true);
      setActiveDrawer('none');
    }
  };

  const handleDeleteSession = async (e: React.MouseEvent, sessionId: string) => {
    e.stopPropagation();
    await KokoApiService.deleteSession(sessionId);
    await fetchSessions();
  };

  const fetchWakewords = useCallback(async () => {
    try {
      const ww = await KokoApiService.getWakewords();
      if (ww && ww.length > 0) {
        setWakewords(ww);
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    if (activeDrawer === 'settings') {
      fetchWakewords();
    }
  }, [activeDrawer, fetchWakewords]);

  const handleAddWakeword = async () => {
    const clean = newWakewordInput.trim().toLowerCase();
    if (!clean || wakewords.includes(clean)) return;
    const updated = [...wakewords, clean];
    setWakewords(updated);
    setNewWakewordInput('');
    await KokoApiService.setWakewords(updated);
  };

  const handleRemoveWakeword = async (word: string) => {
    const updated = wakewords.filter((w) => w !== word);
    setWakewords(updated);
    await KokoApiService.setWakewords(updated);
  };

  const handleCalibrateMic = async () => {
    setCalibratingMic(true);
    setCalibrationFeedback('Midiendo ruido ambiental durante 1.5s...');
    const res = await KokoApiService.calibrateMic();
    setCalibratingMic(false);
    if (res.success && res.threshold !== undefined) {
      setCalibrationFeedback(`¡Calibrado! Umbral VAD: ${res.threshold.toFixed(1)} RMS`);
    } else {
      setCalibrationFeedback('Error calibrando el micrófono.');
    }
    setTimeout(() => setCalibrationFeedback(null), 4000);
  };

  const handleToggleGamingMode = async (enabled?: boolean) => {
    const target = enabled !== undefined ? enabled : !gamingMode;
    const res = await KokoApiService.toggleGamingMode(target);
    setGamingMode(res.gaming_mode);
    setBackendMode(res.mode);
    setResponse({
      status: 'ok',
      result_text: res.gaming_mode
        ? 'Modo Gaming activado (Consumo mínimo en juegos y standby optimizado).'
        : 'Modo Gaming desactivado (Modo estándar restaurado).'
    });
    setShowResultPanel(true);
  };

  const handleToggleWakewordMode = async (enabled?: boolean) => {
    const target = enabled !== undefined ? enabled : !wakewordMode;
    const res = await KokoApiService.toggleWakewordMode(target);
    setWakewordMode(res.wakeword_mode);
    setResponse({
      status: 'ok',
      result_text: res.wakeword_mode
        ? 'Modo Wakeword activado (Standby de bajo consumo escuchando tu palabra clave).'
        : 'Modo Wakeword desactivado (Escucha estándar).'
    });
    setShowResultPanel(true);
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
      <div key={animKey} className={`quick-dock-container ${isClosing ? 'is-closing' : ''} ${gamingMode ? 'gaming-mode-active' : ''}`}>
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
            {/* Left: Classy Editorial Greeting with Typewriter and Active Profile Badge */}
            <div
              className="quick-dock-greeting"
              onClick={() => {
                setSettingsTab('profiles');
                setActiveDrawer(activeDrawer === 'settings' ? 'none' : 'settings');
              }}
              title={`Perfil activo: ${activeProfile?.name || 'Koko'} (Clic para cambiar perfil)`}
              style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}
            >
              <span className="greeting-classy">
                {dispPrefix}
                {dispName && <span className="greeting-name">{dispName}</span>}
                {isTypingGreeting && <span className="typewriter-cursor">|</span>}
              </span>
              {activeProfile && (
                <span
                  style={{
                    fontSize: 10,
                    fontWeight: 700,
                    background: 'rgba(99, 102, 241, 0.12)',
                    color: '#4F46E5',
                    border: '1px solid rgba(99, 102, 241, 0.25)',
                    padding: '2px 7px',
                    borderRadius: 12,
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                  }}
                >
                  <User size={10} />
                  <span>{activeProfile.name}</span>
                </span>
              )}
            </div>

            {/* Right: Actions (History, Settings, Vision, Voice, Sessions) */}
            <div className="quick-dock-header-actions">
              {/* Botón Modo Silencioso (Mute TTS) */}
              <button
                className={`quick-dock-icon-btn ${isTtsMuted ? 'muted-active' : ''}`}
                onClick={() => {
                  const nextVal = !isTtsMuted;
                  setIsTtsMuted(nextVal);
                  localStorage.setItem('koko_tts_muted', nextVal ? 'true' : 'false');
                  if (nextVal) stopSpeaking();
                }}
                title={isTtsMuted ? 'Modo Silencioso ACTIVADO (Sin voz). Clic para activar voz.' : 'Silenciar voz (Modo Silencioso)'}
                style={{ color: isTtsMuted ? '#EF4444' : undefined }}
              >
                {isTtsMuted ? <VolumeX size={16} /> : <Volume2 size={16} />}
              </button>

              {/* Botón Modo Rendimiento (Gaming & Apps pesadas - 0% CPU) */}
              <button
                className={`quick-dock-icon-btn quick-dock-gaming-btn ${gamingMode ? 'gaming-active' : ''}`}
                onClick={() => handleToggleGamingMode()}
                title={gamingMode ? 'Modo Rendimiento ACTIVADO (Consumo 0% en juegos/apps). Clic para desactivar.' : 'Activar Modo Rendimiento (Consumo mínimo 0% CPU)'}
              >
                <Gamepad2 size={16} />
              </button>

              {/* Botón Modo Wakeword Standby (Escucha por palabra clave) */}
              <button
                className={`quick-dock-icon-btn quick-dock-wakeword-btn ${wakewordMode ? 'wakeword-active' : ''}`}
                onClick={() => handleToggleWakewordMode()}
                title={wakewordMode ? 'Modo Wakeword Standby ACTIVADO. Clic para desactivar.' : 'Activar Modo Wakeword (Escucha en reposo por palabra clave)'}
              >
                <Radio size={16} />
              </button>

              <button
                className={`quick-dock-icon-btn ${activeDrawer === 'history' ? 'active' : ''}`}
                onClick={() => setActiveDrawer(activeDrawer === 'history' ? 'none' : 'history')}
                title="Historial de comandos rápidos"
              >
                <HistoryIcon size={16} />
                {history.length > 0 && <span className="badge-count">{history.length}</span>}
              </button>

              <button
                className={`quick-dock-icon-btn ${activeDrawer === 'settings' ? 'active' : ''}`}
                onClick={() => setActiveDrawer(activeDrawer === 'settings' ? 'none' : 'settings')}
                title="Ajustes de Koko"
              >
                <SettingsIcon size={16} />
              </button>

              {/* Botón Centro de Extensiones & APIs */}
              <button
                className={`quick-dock-icon-btn ${activeDrawer === 'extensions' ? 'active' : ''}`}
                onClick={() => {
                  setActiveDrawer(activeDrawer === 'extensions' ? 'none' : 'extensions');
                  updateExtCount();
                }}
                title="Centro de Extensiones & Conectores de APIs"
              >
                <Puzzle size={16} />
                {enabledExtCount > 0 && <span className="badge-count">{enabledExtCount}</span>}
              </button>

              <button
                className={`quick-dock-mic-badge ${isVoiceActive || isListening ? 'active' : ''}`}
                onClick={() => setIsVoiceActive(!isVoiceActive)}
                title={isVoiceActive ? 'Detener micrófono' : 'Activar voz'}
              >
                <Mic size={17} />
              </button>

              {/* Botón de Sesiones destacadas en la cabecera */}
              <button
                className={`quick-dock-session-badge ${activeDrawer === 'sessions' ? 'active' : ''}`}
                onClick={() => setActiveDrawer(activeDrawer === 'sessions' ? 'none' : 'sessions')}
                title="Sesiones de conversación (Restaurar o Crear nueva)"
              >
                <MessageSquare size={15} />
                {sessions.length > 0 && <span className="badge-count">{sessions.length}</span>}
              </button>
            </div>
          </div>

          {/* MAIN INPUT BAR CAPSULE (Hidden when options/drawers are open for clean view) */}
          {activeDrawer === 'none' && (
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

              <textarea
                ref={inputRef}
                rows={1}
                className="quick-dock-input"
                value={isVoiceActive && sttTranscript ? sttTranscript : query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  e.target.style.height = 'auto';
                  e.target.style.height = Math.min(e.target.scrollHeight, 180) + 'px';
                }}
                onKeyDown={handleKeyDown}
                placeholder={
                  listeningByWakeword
                    ? 'Dime, señor... (Escuchando tu orden)'
                    : isListening
                    ? (sttTranscript || 'Escuchando tu voz... Habla ahora.')
                    : 'Pregúntame algo o escribe un comando...'
                }
                disabled={loading}
              />

              {hasQuery && (
                <button
                  className="quick-dock-clear-btn"
                  onClick={() => {
                    setQuery('');
                    if (inputRef.current) {
                      inputRef.current.style.height = 'auto';
                      inputRef.current.focus();
                    }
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
          )}

          {/* MIC ERROR BANNER */}
          {micError && isVoiceActive === false && (
            <div className="quick-dock-mic-error-banner">
              <Mic size={13} />
              <span>{micError}</span>
              <button
                type="button"
                className="quick-dock-mic-reset-btn"
                onClick={async () => {
                  const ok = await KokoApiService.resetMicPermissions();
                  if (ok) {
                    alert('Permisos restablecidos. Reinicia la aplicación para volver a solicitarlos.');
                  } else {
                    alert('Asegúrate de permitir el micrófono en Configuración de Windows → Privacidad → Micrófono.');
                  }
                }}
              >
                Restablecer
              </button>
            </div>
          )}

          {/* EXPANDABLE DRAWER: SESIONES DE CONVERSACIÓN */}
          {activeDrawer === 'sessions' && (
            <div className="quick-dock-drawer-panel">
              <div className="drawer-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <span className="drawer-title" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <MessageSquare size={14} style={{ color: 'var(--accent-lime, #84CC16)' }} />
                  Sesiones de conversación ({sessions.length})
                </span>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <button
                    className="drawer-sub-btn"
                    onClick={handleCreateNewSession}
                    style={{
                      background: 'rgba(132, 204, 22, 0.15)',
                      color: 'var(--accent-lime, #84CC16)',
                      borderColor: 'rgba(132, 204, 22, 0.4)',
                      fontWeight: 600,
                      display: 'flex',
                      alignItems: 'center',
                      gap: '4px'
                    }}
                  >
                    <Plus size={13} /> Nueva sesión
                  </button>
                  <button
                    className="quick-dock-action-btn-sm"
                    onClick={() => setActiveDrawer('none')}
                    title="Cerrar sesiones"
                  >
                    <X size={13} />
                  </button>
                </div>
              </div>

              <div className="drawer-body history-list">
                {sessions.length === 0 ? (
                  <div className="drawer-empty">
                    No hay sesiones guardadas todavía.
                    <br />
                    <button
                      className="drawer-sub-btn"
                      onClick={handleCreateNewSession}
                      style={{ marginTop: '8px', display: 'inline-flex' }}
                    >
                      <Plus size={12} /> Crear primera sesión
                    </button>
                  </div>
                ) : (
                  sessions.map((s) => {
                    const isActive = s.id === activeSessionId;
                    return (
                      <div
                        key={s.id}
                        className="history-row"
                        style={{
                          borderLeft: isActive ? '3px solid var(--accent-lime, #84CC16)' : undefined,
                          background: isActive ? 'rgba(132, 204, 22, 0.08)' : undefined
                        }}
                        onClick={() => handleRestoreSession(s.id)}
                      >
                        <div className="history-query-text" style={{ flex: 1 }}>
                          <MessageSquare
                            size={13}
                            style={{
                              color: isActive ? 'var(--accent-lime, #84CC16)' : '#94A3B8',
                              flexShrink: 0
                            }}
                          />
                          <div style={{ display: 'flex', flexDirection: 'column', gap: '2px', overflow: 'hidden' }}>
                            <span className="history-text-val" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                              {s.title || s.date_str}
                              {isActive && (
                                <span style={{
                                  fontSize: '10px',
                                  padding: '1px 5px',
                                  borderRadius: '4px',
                                  background: 'var(--accent-lime, #84CC16)',
                                  color: '#000',
                                  fontWeight: 700
                                }}>
                                  Activa
                                </span>
                              )}
                            </span>
                            <span style={{ fontSize: '11px', color: '#64748B' }}>
                              {s.date_str} • {s.turn_count} consultas {s.preview ? `• "${s.preview.slice(0, 30)}..."` : ''}
                            </span>
                          </div>
                        </div>
                        <div className="history-meta" style={{ gap: '6px' }}>
                          <button
                            className="drawer-sub-btn"
                            title="Restaurar sesión"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleRestoreSession(s.id);
                            }}
                            style={{ padding: '3px 8px', fontSize: '11px' }}
                          >
                            <RotateCcw size={11} /> Restaurar
                          </button>
                          <button
                            className="drawer-sub-btn"
                            title="Eliminar sesión"
                            onClick={(e) => handleDeleteSession(e, s.id)}
                            style={{ padding: '3px 6px', color: '#EF4444' }}
                          >
                            <Trash2 size={11} />
                          </button>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}

          {/* EXPANDABLE DRAWER: HISTORIAL DE COMANDOS */}
          {activeDrawer === 'history' && (
            <div className="quick-dock-drawer-panel">
              <div className="drawer-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <span className="drawer-title" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <HistoryIcon size={14} /> Historial reciente
                </span>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  {history.length > 0 && (
                    <button className="drawer-sub-btn" onClick={clearHistory}>
                      <Trash2 size={12} /> Borrar todo
                    </button>
                  )}
                  <button
                    className="quick-dock-action-btn-sm"
                    onClick={() => setActiveDrawer('none')}
                    title="Cerrar historial"
                  >
                    <X size={13} />
                  </button>
                </div>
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
              {/* Categorías de Configuración (Tabs minimalistas con botón cerrar integrado) */}
              <div className="settings-tabs-bar">
                <button
                  type="button"
                  className={`settings-tab-btn ${settingsTab === 'general' ? 'active' : ''}`}
                  onClick={() => setSettingsTab('general')}
                >
                  <Palette size={12} /> General
                </button>
                <button
                  type="button"
                  className={`settings-tab-btn ${settingsTab === 'audio' ? 'active' : ''}`}
                  onClick={() => setSettingsTab('audio')}
                >
                  <Volume2 size={12} /> Voz & Audio
                </button>
                <button
                  type="button"
                  className={`settings-tab-btn ${settingsTab === 'ai' ? 'active' : ''}`}
                  onClick={() => setSettingsTab('ai')}
                >
                  <Brain size={12} /> IA & Memoria
                </button>
                <button
                  type="button"
                  className={`settings-tab-btn ${settingsTab === 'profiles' ? 'active' : ''}`}
                  onClick={() => setSettingsTab('profiles')}
                >
                  <Users size={12} /> Perfiles ({profiles.length})
                </button>
                <button
                  type="button"
                  className={`settings-tab-btn ${settingsTab === 'macros' ? 'active' : ''}`}
                  onClick={() => setSettingsTab('macros')}
                >
                  <PlayCircle size={12} /> Macros ({macros.length})
                </button>
                <button
                  type="button"
                  className="settings-tabs-close"
                  onClick={() => setActiveDrawer('none')}
                  title="Cerrar ajustes"
                >
                  <X size={13} />
                </button>
              </div>

              <div className="drawer-body settings-form">
                {/* 1. TAB: GENERAL */}
                {settingsTab === 'general' && (
                  <>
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

                    {/* Global Hotkey Toggle */}
                    <div className="setting-group">
                      <label className="setting-label">
                        <Command size={14} /> Atajo Global para Mostrar / Ocultar Koko
                      </label>
                      <select
                        className="setting-select"
                        value={toggleHotkey}
                        onChange={(e) => handleUpdateToggleHotkey(e.target.value)}
                      >
                        <option value="Ctrl+Shift+K">Ctrl + Shift + K (Predeterminado)</option>
                        <option value="Alt+Space">Alt + Espacio (Estilo Spotlight / Alfred)</option>
                        <option value="Ctrl+Space">Ctrl + Espacio</option>
                        <option value="Ctrl+Shift+Space">Ctrl + Shift + Espacio</option>
                        <option value="Ctrl+Shift+A">Ctrl + Shift + A</option>
                        <option value="F2">F2 (Tecla directa)</option>
                      </select>
                    </div>

                    {/* Language Selection */}
                    <div className="setting-group">
                      <label className="setting-label">
                        <Globe size={14} /> Idioma del Asistente y Reconocimiento de Voz (STT)
                      </label>
                      <select
                        className="setting-select"
                        value={sttLanguage}
                        onChange={(e) => handleUpdateLanguage(e.target.value)}
                      >
                        <option value="auto">Automático (Detección dinámica multilingüe)</option>

                        <optgroup label="Idiomas Principales">
                          <option value="es">Español (España / América Latina)</option>
                          <option value="en">English (US / UK / Global)</option>
                          <option value="fr">Français</option>
                          <option value="de">Deutsch</option>
                          <option value="it">Italiano</option>
                          <option value="pt">Português</option>
                        </optgroup>

                        <optgroup label="Lenguas Cooficiales">
                          <option value="ca">Català (Catalán)</option>
                          <option value="gl">Galego (Gallego)</option>
                          <option value="eu">Euskara (Vasco)</option>
                        </optgroup>

                        <optgroup label="Otros Idiomas Internacionales">
                          <option value="zh">中文 (Chino)</option>
                          <option value="ja">日本語 (Japonés)</option>
                          <option value="ko">한국어 (Coreano)</option>
                          <option value="ru">Русский (Ruso)</option>
                          <option value="ar">العربية (Árabe)</option>
                          <option value="hi">हिन्दी (Hindi)</option>
                          <option value="nl">Nederlands (Holandés)</option>
                          <option value="pl">Polski (Polaco)</option>
                          <option value="sv">Svenska (Sueco)</option>
                          <option value="tr">Türkçe (Turco)</option>
                          <option value="uk">Українська (Ucraniano)</option>
                          <option value="el">Ελληνικά (Griego)</option>
                          <option value="he">עברית (Hebreo)</option>
                          <option value="ro">Română (Rumano)</option>
                          <option value="cs">Čeština (Checo)</option>
                          <option value="hu">Magyar (Húngaro)</option>
                          <option value="da">Dansk (Danés)</option>
                          <option value="fi">Suomi (Finlandés)</option>
                          <option value="no">Norsk (Noruego)</option>
                          <option value="id">Bahasa Indonesia</option>
                          <option value="vi">Tiếng Việt (Vietnamita)</option>
                          <option value="th">ไทย (Tailandés)</option>
                        </optgroup>
                      </select>
                      <p style={{ fontSize: 11, color: '#9CA3AF', margin: '4px 0 0 0', lineHeight: 1.35 }}>
                        Define el idioma de escucha del micrófono y respuestas del asistente.
                      </p>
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
                  </>
                )}

                {/* 2. TAB: VOZ & AUDIO */}
                {settingsTab === 'audio' && (
                  <>
                    {/* Modo Silencioso (Mute TTS) */}
                    <div className="setting-group" style={{ background: 'rgba(239, 68, 68, 0.08)', padding: '10px 12px', borderRadius: 10, border: '1px solid rgba(239, 68, 68, 0.25)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <label className="setting-label" style={{ marginBottom: 0, color: '#EF4444', fontWeight: 700 }}>
                          <VolumeX size={14} color="#EF4444" /> Modo Silencioso (Desactivar TTS)
                        </label>
                        <input
                          type="checkbox"
                          checked={isTtsMuted}
                          onChange={(e) => {
                            const val = e.target.checked;
                            setIsTtsMuted(val);
                            localStorage.setItem('koko_tts_muted', val.toString());
                            if (val) stopSpeaking();
                          }}
                          style={{ cursor: 'pointer', width: 16, height: 16, accentColor: '#EF4444' }}
                        />
                      </div>
                      <p style={{ fontSize: 11, color: '#9CA3AF', margin: '4px 0 0 0', lineHeight: 1.35 }}>
                        Koko nunca responderá hablando; todas las respuestas se mostrarán únicamente en texto en pantalla.
                      </p>
                    </div>

                    {/* Language Selection */}
                    <div className="setting-group">
                      <label className="setting-label">
                        <Globe size={14} /> Idioma de Transcripción (STT) y Micrófono
                      </label>
                      <select
                        className="setting-select"
                        value={sttLanguage}
                        onChange={(e) => handleUpdateLanguage(e.target.value)}
                      >
                        <option value="auto">Automático (Detección dinámica multilingüe)</option>

                        <optgroup label="Idiomas Principales">
                          <option value="es">Español (España / América Latina)</option>
                          <option value="en">English (US / UK / Global)</option>
                          <option value="fr">Français</option>
                          <option value="de">Deutsch</option>
                          <option value="it">Italiano</option>
                          <option value="pt">Português</option>
                        </optgroup>

                        <optgroup label="Lenguas Cooficiales">
                          <option value="ca">Català (Catalán)</option>
                          <option value="gl">Galego (Gallego)</option>
                          <option value="eu">Euskara (Vasco)</option>
                        </optgroup>

                        <optgroup label="Otros Idiomas Internacionales">
                          <option value="zh">中文 (Chino)</option>
                          <option value="ja">日本語 (Japonés)</option>
                          <option value="ko">한국어 (Coreano)</option>
                          <option value="ru">Русский (Ruso)</option>
                          <option value="ar">العربية (Árabe)</option>
                          <option value="hi">हिन्दी (Hindi)</option>
                          <option value="nl">Nederlands (Holandés)</option>
                          <option value="pl">Polski (Polaco)</option>
                          <option value="sv">Svenska (Sueco)</option>
                          <option value="tr">Türkçe (Turco)</option>
                          <option value="uk">Українська (Ucraniano)</option>
                          <option value="el">Ελληνικά (Griego)</option>
                          <option value="he">עברית (Hebreo)</option>
                          <option value="ro">Română (Rumano)</option>
                          <option value="cs">Čeština (Checo)</option>
                          <option value="hu">Magyar (Húngaro)</option>
                          <option value="da">Dansk (Danés)</option>
                          <option value="fi">Suomi (Finlandés)</option>
                          <option value="no">Norsk (Noruego)</option>
                          <option value="id">Bahasa Indonesia</option>
                          <option value="vi">Tiếng Việt (Vietnamita)</option>
                          <option value="th">ไทย (Tailandés)</option>
                        </optgroup>
                      </select>
                      <p style={{ fontSize: 11, color: '#9CA3AF', margin: '4px 0 0 0', lineHeight: 1.35 }}>
                        Idioma utilizado para transcribir la voz al hablar con el micrófono.
                      </p>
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
                        <optgroup label="Voces Multilingües Avanzadas (Edge Neural)">
                          <option value="en-US-BrianMultilingualNeural">Brian Multilingüe (Español, Inglés, Francés, Alemán, Italiano)</option>
                          <option value="en-US-AndrewMultilingualNeural">Andrew Multilingüe (Natural & Conversacional)</option>
                          <option value="en-US-AvaMultilingualNeural">Ava Multilingüe (Clara & Expresiva)</option>
                          <option value="en-US-EmmaMultilingualNeural">Emma Multilingüe (Formal & Neutra)</option>
                        </optgroup>
                        <optgroup label="Voces en Español (España y Latinoamérica)">
                          <option value="es-ES-AlvaroNeural">Álvaro (España - Masculino / Formal)</option>
                          <option value="es-ES-ElviraNeural">Elvira (España - Femenino / Koko Predeterminado)</option>
                          <option value="es-MX-DaliaNeural">Dalia (México - Femenino)</option>
                          <option value="es-AR-ElenaNeural">Elena (Argentina - Femenino)</option>
                          <option value="es-ES-XimenaNeural">Ximena (España - Joven)</option>
                        </optgroup>
                        <optgroup label="Voces en Francés (Francia y Canadá)">
                          <option value="fr-FR-HenriNeural">Henri (Francia - Masculino)</option>
                          <option value="fr-FR-DeniseNeural">Denise (Francia - Femenino)</option>
                          <option value="fr-CA-JeanNeural">Jean (Canadá - Masculino)</option>
                          <option value="fr-CA-SylvieNeural">Sylvie (Canadá - Femenino)</option>
                        </optgroup>
                        <optgroup label="Voces en Inglés (UK & US)">
                          <option value="en-GB-RyanNeural">Ryan (Reino Unido - Estilo JARVIS)</option>
                          <option value="en-GB-ThomasNeural">Thomas (Reino Unido - Formal)</option>
                          <option value="en-US-JennyNeural">Jenny (Estados Unidos - Femenino)</option>
                          <option value="en-US-ChristopherNeural">Christopher (Estados Unidos - Masculino)</option>
                          <option value="en-US-GuyNeural">Guy (Estados Unidos - Dinámico)</option>
                        </optgroup>
                        <optgroup label="Voces en Alemán, Italiano y Portugués">
                          <option value="de-DE-ConradNeural">Conrad (Alemán - Masculino)</option>
                          <option value="de-DE-KatjaNeural">Katja (Alemán - Femenino)</option>
                          <option value="it-IT-DiegoNeural">Diego (Italiano - Masculino)</option>
                          <option value="it-IT-ElsaNeural">Elsa (Italiano - Femenino)</option>
                          <option value="pt-PT-DuarteNeural">Duarte (Portugués - Portugal)</option>
                          <option value="pt-BR-AntonioNeural">Antonio (Portugués - Brasil)</option>
                        </optgroup>
                        <optgroup label="Voces en Catalán y Lenguas Cooficiales">
                          <option value="ca-ES-EnricNeural">Enric (Catalán - Masculino)</option>
                          <option value="ca-ES-JoanaNeural">Joana (Catalán - Femenino)</option>
                        </optgroup>
                        <optgroup label="Voces en Asiático (Japonés, Chino, Coreano)">
                          <option value="ja-JP-KeitaNeural">Keita (Japonés - Masculino)</option>
                          <option value="ja-JP-NanamiNeural">Nanami (Japonés - Femenino)</option>
                          <option value="zh-CN-YunxiNeural">Yunxi (Chino Mandarín - Masculino)</option>
                          <option value="ko-KR-InJoonNeural">InJoon (Coreano - Masculino)</option>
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
                        <option value="normal">Estándar</option>
                        <option value="detailed">Detallada / Explicativa</option>
                      </select>
                    </div>

                    {/* Modo Rendimiento (Gaming & Consumo Mínimo) */}
                    <div className="setting-group" style={{ background: 'rgba(245, 158, 11, 0.08)', padding: '10px 12px', borderRadius: 10, border: '1px solid rgba(245, 158, 11, 0.25)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <label className="setting-label" style={{ marginBottom: 0, color: '#D97706', fontWeight: 700 }}>
                          <Gamepad2 size={14} color="#D97706" /> Modo Rendimiento (Gaming / 0% CPU)
                        </label>
                        <input
                          type="checkbox"
                          checked={gamingMode}
                          onChange={(e) => handleToggleGamingMode(e.target.checked)}
                          style={{ cursor: 'pointer', width: 16, height: 16, accentColor: '#F59E0B' }}
                        />
                      </div>
                      <p style={{ fontSize: 11, color: '#6B7280', margin: '4px 0 8px 0', lineHeight: 1.4 }}>
                        Reduce el consumo al mínimo absoluto (0% CPU/VRAM en segundo plano) y filtra la voz en llamadas/Discord para despertar solo con tu palabra clave mientras juegas o trabajas.
                      </p>

                      {/* Subopción: Modelo STT en Rendimiento */}
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 6, paddingTop: 6, borderTop: '1px solid rgba(245, 158, 11, 0.15)' }}>
                        <span style={{ fontSize: 11, fontWeight: 600, color: '#92400E' }}>
                          Modelo Whisper en Rendimiento:
                        </span>
                        <select
                          className="setting-select"
                          value={sttModelGaming}
                          onChange={async (e) => {
                            const val = e.target.value;
                            setSttModelGaming(val);
                            localStorage.setItem('koko_stt_model_gaming', val);
                            await KokoApiService.updateGamingConfig({ stt_model_gaming: val });
                          }}
                          style={{ fontSize: 11, padding: '3px 8px', maxWidth: 160 }}
                        >
                          <option value="tiny">Tiny (Ultrarrápido / &lt;10MB)</option>
                          <option value="base">Base (Ligero)</option>
                          <option value="small">Small (Equilibrado / Recomendado)</option>
                          <option value="medium">Medium (Máxima Precisión)</option>
                        </select>
                      </div>
                    </div>

                    {/* Modo Wakeword Standby Toggle */}
                    <div className="setting-group">
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <label className="setting-label" style={{ marginBottom: 0 }}>
                          <Radio size={14} /> Escucha Continua por Wakeword (Standby)
                        </label>
                        <input
                          type="checkbox"
                          checked={wakewordMode}
                          onChange={(e) => handleToggleWakewordMode(e.target.checked)}
                          style={{ cursor: 'pointer', width: 16, height: 16, accentColor: '#06B6D4' }}
                        />
                      </div>
                      <p style={{ fontSize: 11, color: '#9CA3AF', margin: '4px 0 0 0', lineHeight: 1.4 }}>
                        Mantiene el micrófono en reposo ultrarrápido escuchando únicamente tus palabras clave de activación sin consumir CPU.
                      </p>
                    </div>

                    {/* Wakewords Personalizables */}
                    <div className="setting-group">
                      <label className="setting-label">
                        <Sparkles size={14} /> Palabras de Activación (Wakewords)
                      </label>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '8px' }}>
                        {wakewords.map((w) => (
                          <span
                            key={w}
                            style={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: '4px',
                              background: 'rgba(132, 204, 22, 0.15)',
                              color: '#65A30D',
                              border: '1px solid rgba(132, 204, 22, 0.35)',
                              padding: '2px 8px',
                              borderRadius: '6px',
                              fontSize: '12px',
                              fontWeight: 600
                            }}
                          >
                            "{w}"
                            <button
                              type="button"
                              onClick={() => handleRemoveWakeword(w)}
                              style={{
                                background: 'none',
                                border: 'none',
                                cursor: 'pointer',
                                color: '#EF4444',
                                padding: '0 2px',
                                display: 'inline-flex'
                              }}
                              title="Eliminar wakeword"
                            >
                              <X size={11} />
                            </button>
                          </span>
                        ))}
                      </div>
                      <div style={{ display: 'flex', gap: '6px' }}>
                        <input
                          type="text"
                          className="setting-select"
                          placeholder="Nueva palabra (ej. koko)"
                          value={newWakewordInput}
                          onChange={(e) => setNewWakewordInput(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              e.preventDefault();
                              handleAddWakeword();
                            }
                          }}
                          style={{ flex: 1 }}
                        />
                        <button
                          type="button"
                          className="drawer-sub-btn"
                          onClick={handleAddWakeword}
                          disabled={!newWakewordInput.trim()}
                          style={{
                            background: 'var(--accent-lime, #84CC16)',
                            color: '#000',
                            fontWeight: 700,
                            padding: '0 12px'
                          }}
                        >
                          <Plus size={13} /> Añadir
                        </button>
                      </div>
                    </div>

                    {/* Calibración de Micrófono / VAD */}
                    <div className="setting-group">
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <label className="setting-label" style={{ marginBottom: 0 }}>
                          <Mic size={14} /> Calibración Sensibilidad VAD
                        </label>
                        <button
                          type="button"
                          className="drawer-sub-btn"
                          onClick={handleCalibrateMic}
                          disabled={calibratingMic}
                          style={{
                            background: 'rgba(132, 204, 22, 0.15)',
                            color: '#65A30D',
                            borderColor: 'rgba(132, 204, 22, 0.4)',
                            fontWeight: 600,
                            display: 'flex',
                            alignItems: 'center',
                            gap: '4px'
                          }}
                        >
                          <Sliders size={12} /> {calibratingMic ? 'Midiendo...' : 'Calibrar Micrófono'}
                        </button>
                      </div>
                      {calibrationFeedback && (
                        <p style={{ fontSize: 11, color: 'var(--accent-lime, #84CC16)', margin: '4px 0 0 0', fontWeight: 600 }}>
                          {calibrationFeedback}
                        </p>
                      )}
                    </div>

                    {/* Monitor de Audio y Micrófono en Vivo */}
                    <div className="setting-group" style={{ background: 'rgba(0,0,0,0.3)', padding: '12px 14px', borderRadius: '12px', border: '1px solid rgba(255,255,255,0.08)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                        <span style={{ fontSize: '12.5px', fontWeight: 600, color: '#f3f4f6', display: 'flex', alignItems: 'center', gap: '6px' }}>
                          {(wakewordMode || gamingMode) ? (
                            <Mic size={14} style={{ color: audioTelemetry?.is_speaking ? '#10B981' : '#A3E635' }} />
                          ) : (
                            <MicOff size={14} style={{ color: '#9CA3AF' }} />
                          )}
                          Monitor de Micrófono
                        </span>
                        <span style={{ fontSize: '11px', color: (wakewordMode || gamingMode) ? (audioTelemetry?.is_speaking ? '#10B981' : '#A3E635') : '#9CA3AF', fontWeight: 700 }}>
                          {!(wakewordMode || gamingMode)
                            ? '⚪ Micrófono Apagado (Inactivo)'
                            : audioTelemetry?.is_speaking
                            ? '🎙️ Voz Detectada (Hablando)'
                            : '🟢 Escuchando Palabra Clave'}
                        </span>
                      </div>

                      {/* VU Level Bar */}
                      <div style={{ height: '8px', background: 'rgba(255,255,255,0.08)', borderRadius: '4px', overflow: 'hidden', position: 'relative', marginBottom: '8px' }}>
                        <div
                          style={{
                            height: '100%',
                            width: (wakewordMode || gamingMode)
                              ? `${Math.min(100, Math.max(0, ((audioTelemetry?.live_rms || 0) / 1200) * 100))}%`
                              : '0%',
                            background: audioTelemetry?.is_speaking ? 'linear-gradient(90deg, #10B981, #34D399)' : 'linear-gradient(90deg, #84CC16, #EAB308)',
                            transition: 'width 0.1s ease',
                          }}
                        />
                        {(wakewordMode || gamingMode) && (
                          <div
                            style={{
                              position: 'absolute',
                              top: 0,
                              bottom: 0,
                              left: `${Math.min(95, Math.max(5, ((audioTelemetry?.threshold || 270) / 1200) * 100))}%`,
                              width: '2px',
                              background: '#EF4444',
                              boxShadow: '0 0 4px #EF4444',
                            }}
                            title="Umbral de activación"
                          />
                        )}
                      </div>

                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: '#9CA3AF' }}>
                        <span>Nivel: <strong style={{ color: (wakewordMode || gamingMode) ? '#F3F4F6' : '#6B7280' }}>{(wakewordMode || gamingMode) ? `${audioTelemetry?.live_rms || 0} RMS` : 'Inactivo'}</strong></span>
                        <span>Ruido base: <strong style={{ color: (wakewordMode || gamingMode) ? '#F3F4F6' : '#6B7280' }}>{(wakewordMode || gamingMode) ? `${audioTelemetry?.ambient_rms || 200} RMS` : 'Inactivo'}</strong></span>
                        <span>Umbral: <strong style={{ color: (wakewordMode || gamingMode) ? '#EF4444' : '#6B7280' }}>{(wakewordMode || gamingMode) ? `${audioTelemetry?.threshold || 270} RMS` : 'Inactivo'}</strong></span>
                      </div>
                    </div>
                  </>
                )}

                {/* 3. TAB: IA & MEMORIA */}
                {settingsTab === 'ai' && (
                  <>
                    {/* Modo Ultra Toggle */}
                    <div className="setting-group" style={{ background: 'rgba(168, 85, 247, 0.08)', padding: '10px 12px', borderRadius: 10, border: '1px solid rgba(168, 85, 247, 0.22)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <label className="setting-label" style={{ marginBottom: 0, color: '#A855F7', fontWeight: 700 }}>
                          <Zap size={14} color="#A855F7" /> Modo Ultra (NLU LLM Puro)
                        </label>
                        <input
                          type="checkbox"
                          checked={ultraMode}
                          onChange={async (e) => {
                            const val = e.target.checked;
                            setUltraMode(val);
                            await KokoApiService.toggleUltraMode(val);
                          }}
                          style={{ cursor: 'pointer', width: 16, height: 16, accentColor: '#A855F7' }}
                        />
                      </div>
                      <p style={{ fontSize: 11, color: '#6B7280', margin: '4px 0 0 0', lineHeight: 1.35 }}>
                        Omite el pattern matching heurístico y clasifica siempre cada consulta con la IA. Mayor resiliencia ante variaciones fonéticas y frases ambiguas.
                      </p>
                    </div>

                    {/* Auto-Ultra Toggle */}
                    <div className="setting-group" style={{ background: 'rgba(16, 185, 129, 0.08)', padding: '10px 12px', borderRadius: 10, border: '1px solid rgba(16, 185, 129, 0.22)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <label className="setting-label" style={{ marginBottom: 0, color: '#059669', fontWeight: 700 }}>
                          <Sparkles size={14} color="#059669" /> Auto-Ultra Inteligente
                        </label>
                        <input
                          type="checkbox"
                          checked={autoUltra}
                          onChange={async (e) => {
                            const val = e.target.checked;
                            setAutoUltra(val);
                            await KokoApiService.toggleAutoUltra(val);
                          }}
                          style={{ cursor: 'pointer', width: 16, height: 16, accentColor: '#059669' }}
                        />
                      </div>
                      <p style={{ fontSize: 11, color: '#6B7280', margin: '4px 0 0 0', lineHeight: 1.35 }}>
                        Activa el Modo Ultra automáticamente en oraciones largas, subordinadas o complejas donde el analizador rápido precise comprensión global de significado.
                      </p>
                    </div>

                    {/* Core Memory / Memoria Persistente */}
                    <div className="setting-group" style={{ background: 'rgba(59, 130, 246, 0.06)', padding: '12px 14px', borderRadius: 10, border: '1px solid rgba(59, 130, 246, 0.22)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                        <label className="setting-label" style={{ marginBottom: 0, color: '#2563EB', fontWeight: 700 }}>
                          <Bookmark size={14} color="#2563EB" /> Memoria Persistente (Entre Sesiones)
                        </label>
                        {memorySavedToast && (
                          <span style={{ fontSize: 11, color: '#10B981', fontWeight: 700, display: 'flex', alignItems: 'center', gap: 4 }}>
                            <Check size={12} /> Guardado
                          </span>
                        )}
                      </div>
                      <p style={{ fontSize: 11, color: '#64748B', margin: '2px 0 8px 0', lineHeight: 1.35 }}>
                        Escribe aquí datos, instrucciones o preferencias que deseas que Koko recuerde permanentemente en todas las sesiones (ej: proyectos actuales, preferencias de respuesta, perfil profesional).
                      </p>
                      <textarea
                        className="core-memory-textarea"
                        placeholder="Ejemplo: Mi nombre es Luis. Soy desarrollador de software. Prefiero respuestas directas y claras en español. Trabajo principalmente con Python, React y Tauri..."
                        value={coreMemory}
                        onChange={(e) => setCoreMemory(e.target.value)}
                        rows={4}
                      />
                      <button
                        type="button"
                        className="drawer-sub-btn"
                        onClick={handleSaveCoreMemory}
                        disabled={savingMemory}
                        style={{
                          background: '#2563EB',
                          color: '#FFFFFF',
                          fontWeight: 700,
                          padding: '7px 12px',
                          borderRadius: 8,
                          border: 'none',
                          marginTop: 6,
                          width: '100%',
                          justifyContent: 'center',
                          cursor: 'pointer',
                          display: 'flex',
                          alignItems: 'center',
                          gap: 6
                        }}
                      >
                        <Bookmark size={13} />
                        <span>{savingMemory ? 'Guardando...' : memorySavedToast ? '¡Memoria Guardada!' : 'Guardar Memoria Persistente'}</span>
                      </button>
                    </div>
                  </>
                )}

                {/* 4. TAB: PERFILES (Instancias IA: Koko, JARVIS, etc.) */}
                {settingsTab === 'profiles' && (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                      <label className="setting-label" style={{ fontWeight: 700, color: '#1E293B', marginBottom: 0 }}>
                        <Users size={14} style={{ color: '#6366F1' }} /> Perfiles de Asistente ({profiles.length})
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingProfileId(null);
                          setProfileForm({
                            name: '',
                            icon: 'user',
                            description: '',
                            system_prompt: '',
                            voice_id: ttsVoice || 'es-ES-ElviraNeural',
                            voice_rate: 1.0,
                            verbosity: 'concise',
                            ultra_mode: false,
                            core_memory: '',
                            active_extensions: ['email', 'youtube', 'weather', 'music'],
                          });
                          setShowAddProfile(!showAddProfile);
                        }}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 4,
                          background: 'rgba(99, 102, 241, 0.1)',
                          border: '1px solid rgba(99, 102, 241, 0.3)',
                          color: '#4F46E5',
                          borderRadius: 6,
                          padding: '3px 8px',
                          fontSize: 11,
                          fontWeight: 700,
                          cursor: 'pointer',
                        }}
                      >
                        <Plus size={12} /> {showAddProfile ? 'Cancelar' : 'Nuevo Perfil'}
                      </button>
                    </div>

                    {/* Formulario de Crear o Editar Perfil */}
                    {showAddProfile && (
                      <div
                        style={{
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 6,
                          background: '#F8FAFC',
                          border: '1px solid #CBD5E1',
                          borderRadius: 8,
                          padding: 10,
                          marginBottom: 6,
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <span style={{ fontSize: 11, fontWeight: 700, color: '#334155' }}>
                            {editingProfileId ? 'Editar Perfil' : 'Nuevo Perfil de Asistente'}
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              setShowAddProfile(false);
                              setEditingProfileId(null);
                            }}
                            style={{ background: 'none', border: 'none', color: '#94A3B8', cursor: 'pointer' }}
                          >
                            <X size={13} />
                          </button>
                        </div>

                        <div>
                          <label style={{ fontSize: 10, fontWeight: 600, color: '#64748B' }}>Nombre del Perfil</label>
                          <input
                            type="text"
                            value={profileForm.name || ''}
                            onChange={(e) => setProfileForm({ ...profileForm, name: e.target.value })}
                            placeholder="Ej: JARVIS, Asistente Dev, Estudio..."
                            style={{ width: '100%', boxSizing: 'border-box', fontSize: 11, padding: '5px 8px', borderRadius: 6, border: '1px solid #CBD5E1' }}
                          />
                        </div>

                        <div>
                          <label style={{ fontSize: 10, fontWeight: 600, color: '#64748B' }}>Descripción breve</label>
                          <input
                            type="text"
                            value={profileForm.description || ''}
                            onChange={(e) => setProfileForm({ ...profileForm, description: e.target.value })}
                            placeholder="Ej: Asistente técnico de alta precisión"
                            style={{ width: '100%', boxSizing: 'border-box', fontSize: 11, padding: '5px 8px', borderRadius: 6, border: '1px solid #CBD5E1' }}
                          />
                        </div>

                        <div>
                          <label style={{ fontSize: 10, fontWeight: 600, color: '#64748B' }}>Prompt de Personalidad / Preprompt (Opcional)</label>
                          <textarea
                            value={profileForm.system_prompt || ''}
                            onChange={(e) => setProfileForm({ ...profileForm, system_prompt: e.target.value })}
                            placeholder="Opcional. Déjalo vacío de base para responder en el idioma configurado sin forzar español..."
                            style={{ width: '100%', boxSizing: 'border-box', minHeight: 40, maxHeight: 70, fontSize: 11, padding: '5px 8px', borderRadius: 6, border: '1px solid #CBD5E1', resize: 'vertical' }}
                          />
                        </div>

                        <div style={{ display: 'flex', gap: 6 }}>
                          <div style={{ flex: 1 }}>
                            <label style={{ fontSize: 10, fontWeight: 600, color: '#64748B' }}>Voz Asignada</label>
                            <select
                              value={profileForm.voice_id || 'es-ES-ElviraNeural'}
                              onChange={(e) => setProfileForm({ ...profileForm, voice_id: e.target.value })}
                              style={{ width: '100%', fontSize: 11, padding: '4px 6px', borderRadius: 6, border: '1px solid #CBD5E1' }}
                            >
                              <optgroup label="Multilingües">
                                <option value="en-US-BrianMultilingualNeural">Brian Multilingüe</option>
                                <option value="en-US-AndrewMultilingualNeural">Andrew Multilingüe</option>
                                <option value="en-US-AvaMultilingualNeural">Ava Multilingüe</option>
                              </optgroup>
                              <optgroup label="Español">
                                <option value="es-ES-ElviraNeural">Elvira (España - Femenino)</option>
                                <option value="es-ES-AlvaroNeural">Álvaro (España - Masculino)</option>
                                <option value="es-MX-DaliaNeural">Dalia (México - Femenino)</option>
                                <option value="es-AR-ElenaNeural">Elena (Argentina - Femenino)</option>
                              </optgroup>
                              <optgroup label="Francés">
                                <option value="fr-FR-HenriNeural">Henri (Francia - Masculino)</option>
                                <option value="fr-FR-DeniseNeural">Denise (Francia - Femenino)</option>
                                <option value="fr-CA-JeanNeural">Jean (Canadá - Masculino)</option>
                              </optgroup>
                              <optgroup label="Inglés">
                                <option value="en-GB-RyanNeural">Ryan (UK - JARVIS)</option>
                                <option value="en-GB-ThomasNeural">Thomas (UK - Formal)</option>
                                <option value="en-US-JennyNeural">Jenny (US - Femenino)</option>
                                <option value="en-US-ChristopherNeural">Christopher (US - Masculino)</option>
                              </optgroup>
                              <optgroup label="Otros Idiomas">
                                <option value="de-DE-ConradNeural">Conrad (Alemán)</option>
                                <option value="it-IT-DiegoNeural">Diego (Italiano)</option>
                                <option value="pt-PT-DuarteNeural">Duarte (Portugués)</option>
                                <option value="ca-ES-EnricNeural">Enric (Catalán)</option>
                                <option value="ja-JP-KeitaNeural">Keita (Japonés)</option>
                              </optgroup>
                            </select>
                          </div>
                          <div style={{ width: 90 }}>
                            <label style={{ fontSize: 10, fontWeight: 600, color: '#64748B' }}>Modo Resp.</label>
                            <select
                              value={profileForm.verbosity || 'concise'}
                              onChange={(e) => setProfileForm({ ...profileForm, verbosity: e.target.value as any })}
                              style={{ width: '100%', fontSize: 11, padding: '4px 4px', borderRadius: 6, border: '1px solid #CBD5E1' }}
                            >
                              <option value="concise">Concisa</option>
                              <option value="normal">Normal</option>
                              <option value="detailed">Detallada</option>
                            </select>
                          </div>
                        </div>

                        <div>
                          <label style={{ fontSize: 10, fontWeight: 600, color: '#64748B' }}>Memoria Persistente Dedicada</label>
                          <textarea
                            value={profileForm.core_memory || ''}
                            onChange={(e) => setProfileForm({ ...profileForm, core_memory: e.target.value })}
                            placeholder="Recuerdos específicos de este perfil (proyectos, estilo, rol)..."
                            style={{ width: '100%', boxSizing: 'border-box', minHeight: 35, maxHeight: 60, fontSize: 11, padding: '5px 8px', borderRadius: 6, border: '1px solid #CBD5E1', resize: 'vertical' }}
                          />
                        </div>

                        <div style={{ display: 'flex', gap: 6, marginTop: 2 }}>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!profileForm.name?.trim()) return;
                              const saved = await KokoApiService.saveProfile({
                                ...profileForm,
                                id: editingProfileId || undefined,
                              });
                              if (saved) {
                                setShowAddProfile(false);
                                setEditingProfileId(null);
                                const res = await KokoApiService.getProfiles();
                                if (res.profiles) setProfiles(res.profiles);
                                if (res.active_profile) setActiveProfile(res.active_profile);
                              }
                            }}
                            style={{
                              flex: 1,
                              background: '#4F46E5',
                              color: '#FFFFFF',
                              border: 'none',
                              borderRadius: 6,
                              padding: '5px 10px',
                              fontSize: 11,
                              fontWeight: 700,
                              cursor: 'pointer',
                            }}
                          >
                            {editingProfileId ? 'Guardar Cambios' : 'Crear Perfil'}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setShowAddProfile(false);
                              setEditingProfileId(null);
                            }}
                            style={{
                              background: '#F1F5F9',
                              color: '#64748B',
                              border: '1px solid #CBD5E1',
                              borderRadius: 6,
                              padding: '5px 10px',
                              fontSize: 11,
                              fontWeight: 600,
                              cursor: 'pointer',
                            }}
                          >
                            Cancelar
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Lista de Perfiles sin scroll-trap */}
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {profiles.map((p) => {
                        const isActive = activeProfile?.id === p.id || p.is_active;
                        return (
                          <div
                            key={p.id}
                            style={{
                              display: 'flex',
                              flexDirection: 'column',
                              gap: 4,
                              padding: '8px 10px',
                              background: isActive ? 'rgba(99, 102, 241, 0.06)' : '#FFFFFF',
                              border: isActive ? '1.5px solid #6366F1' : '1px solid #E2E8F0',
                              borderRadius: 8,
                              fontSize: 11,
                            }}
                          >
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                <User size={13} style={{ color: isActive ? '#4F46E5' : '#64748B' }} />
                                <span style={{ fontWeight: 700, color: '#1E293B', fontSize: 12 }}>{p.name}</span>
                                {isActive && (
                                  <span style={{ fontSize: 9, fontWeight: 700, background: '#4F46E5', color: '#FFF', padding: '1px 6px', borderRadius: 10 }}>
                                    ACTIVO
                                  </span>
                                )}
                              </div>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                                {!isActive && (
                                  <button
                                    type="button"
                                    onClick={() => handleSwitchProfile(p.id)}
                                    style={{
                                      background: 'rgba(99, 102, 241, 0.1)',
                                      color: '#4F46E5',
                                      border: '1px solid rgba(99, 102, 241, 0.3)',
                                      borderRadius: 6,
                                      padding: '2px 8px',
                                      fontSize: 10,
                                      fontWeight: 700,
                                      cursor: 'pointer',
                                    }}
                                  >
                                    Activar
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => {
                                    setEditingProfileId(p.id);
                                    setProfileForm({ ...p });
                                    setShowAddProfile(true);
                                  }}
                                  style={{ background: 'transparent', border: 'none', color: '#64748B', cursor: 'pointer', padding: 2 }}
                                  title="Editar perfil"
                                >
                                  <Edit2 size={13} />
                                </button>
                                {profiles.length > 1 && (
                                  <button
                                    type="button"
                                    onClick={async () => {
                                      const ok = await KokoApiService.deleteProfile(p.id);
                                      if (ok) {
                                        const res = await KokoApiService.getProfiles();
                                        if (res.profiles) setProfiles(res.profiles);
                                        if (res.active_profile) setActiveProfile(res.active_profile);
                                      }
                                    }}
                                    style={{ background: 'transparent', border: 'none', color: '#94A3B8', cursor: 'pointer', padding: 2 }}
                                    title="Eliminar perfil"
                                  >
                                    <Trash2 size={13} />
                                  </button>
                                )}
                              </div>
                            </div>

                            {p.description && (
                              <span style={{ fontSize: 10.5, color: '#64748B', lineHeight: 1.25 }}>
                                {p.description}
                              </span>
                            )}

                            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', paddingTop: 2 }}>
                              <span style={{ fontSize: 10, color: '#475569', background: '#F1F5F9', padding: '2px 6px', borderRadius: 4, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                                <Volume2 size={10} /> {p.voice_id || 'Elvira'}
                              </span>
                              <span style={{ fontSize: 10, color: '#475569', background: '#F1F5F9', padding: '2px 6px', borderRadius: 4, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                                <MessageSquare size={10} /> {p.verbosity === 'detailed' ? 'Detallada' : p.verbosity === 'normal' ? 'Normal' : 'Concisa'}
                              </span>
                              {p.core_memory && (
                                <span style={{ fontSize: 10, color: '#059669', background: 'rgba(16, 185, 129, 0.1)', padding: '2px 6px', borderRadius: 4, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                                  <Brain size={10} /> Memoria activa
                                </span>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </>
                )}

                {/* 5. TAB: MACROS */}
                {settingsTab === 'macros' && (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                      <span style={{ fontSize: 11, fontWeight: 700, color: '#475569' }}>
                        Macros Automatizadas ({macros.length})
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setShowAddMacro(!showAddMacro);
                          setEditingMacroName(null);
                          setNewMacroName('');
                          setNewMacroTriggers('');
                          setNewMacroCommands('');
                        }}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 4,
                          fontSize: 11,
                          padding: '3px 8px',
                          background: 'rgba(59, 130, 246, 0.1)',
                          border: '1px solid rgba(59, 130, 246, 0.3)',
                          borderRadius: 6,
                          color: '#2563EB',
                          fontWeight: 700,
                          cursor: 'pointer',
                        }}
                      >
                        <Plus size={11} /> {showAddMacro ? 'Cancelar' : 'Nueva Macro'}
                      </button>
                    </div>

                    {/* Add / Edit Macro Form */}
                    {showAddMacro && (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, padding: 8, background: '#F8FAFC', border: '1px solid #CBD5E1', borderRadius: 8, marginBottom: 6 }}>
                        <span style={{ fontSize: 11, fontWeight: 700, color: '#2563EB' }}>
                          {editingMacroName ? `Modificar Macro: ${editingMacroName}` : 'Crear Nueva Macro'}
                        </span>
                        <input
                          type="text"
                          placeholder="Nombre (ej: modo_estudio)"
                          value={newMacroName}
                          onChange={(e) => setNewMacroName(e.target.value)}
                          className="setting-select"
                          style={{ fontSize: 11, padding: '4px 6px' }}
                        />
                        <input
                          type="text"
                          placeholder="Palabras clave (ej: modo estudio, a estudiar)"
                          value={newMacroTriggers}
                          onChange={(e) => setNewMacroTriggers(e.target.value)}
                          className="setting-select"
                          style={{ fontSize: 11, padding: '4px 6px' }}
                        />
                        <input
                          type="text"
                          placeholder="Comandos separados por punto y coma (ej: pon el volumen al 20%; pon música lo-fi)"
                          value={newMacroCommands}
                          onChange={(e) => setNewMacroCommands(e.target.value)}
                          className="setting-select"
                          style={{ fontSize: 11, padding: '4px 6px' }}
                        />
                        <div style={{ display: 'flex', gap: 6 }}>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!newMacroName.trim() || !newMacroTriggers.trim() || !newMacroCommands.trim()) return;
                              const trigs = newMacroTriggers.split(',').map((t) => t.trim()).filter(Boolean);
                              const cmds = newMacroCommands.split(';').map((c) => c.trim()).filter(Boolean);
                              const ok = await KokoApiService.saveMacro(
                                {
                                  name: newMacroName.trim(),
                                  triggers: trigs,
                                  commands: cmds,
                                },
                                editingMacroName || undefined
                              );
                              if (ok) {
                                const updated = await KokoApiService.getMacros();
                                setMacros(updated);
                                setNewMacroName('');
                                setNewMacroTriggers('');
                                setNewMacroCommands('');
                                setEditingMacroName(null);
                                setShowAddMacro(false);
                              }
                            }}
                            style={{
                              background: '#2563EB',
                              color: '#FFFFFF',
                              border: 'none',
                              borderRadius: 6,
                              padding: '5px 10px',
                              fontSize: 11,
                              fontWeight: 700,
                              cursor: 'pointer',
                              flex: 1,
                            }}
                          >
                            {editingMacroName ? 'Guardar Cambios' : 'Guardar Macro'}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setShowAddMacro(false);
                              setEditingMacroName(null);
                              setNewMacroName('');
                              setNewMacroTriggers('');
                              setNewMacroCommands('');
                            }}
                            style={{
                              background: '#F1F5F9',
                              color: '#64748B',
                              border: '1px solid #CBD5E1',
                              borderRadius: 6,
                              padding: '5px 10px',
                              fontSize: 11,
                              fontWeight: 600,
                              cursor: 'pointer',
                            }}
                          >
                            Cancelar
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Macro list sin scroll-trap */}
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {macros.map((m) => (
                        <div
                          key={m.name}
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            padding: '6px 8px',
                            background: '#FFFFFF',
                            border: '1px solid #E2E8F0',
                            borderRadius: 6,
                            fontSize: 11,
                          }}
                        >
                          <div style={{ display: 'flex', flexDirection: 'column', overflow: 'hidden', maxWidth: '78%' }}>
                            <span style={{ fontWeight: 700, color: '#1E293B' }}>{m.name}</span>
                            <span style={{ fontSize: 10, color: '#64748B', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                              [{m.triggers.slice(0, 2).join(', ')}] → {m.commands.length} acciones
                            </span>
                          </div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingMacroName(m.name);
                                setNewMacroName(m.name);
                                setNewMacroTriggers(m.triggers.join(', '));
                                setNewMacroCommands(m.commands.join('; '));
                                setShowAddMacro(true);
                              }}
                              style={{ background: 'transparent', border: 'none', color: '#64748B', cursor: 'pointer', padding: 2 }}
                              title="Modificar macro"
                            >
                              <Edit2 size={13} />
                            </button>
                            <button
                              type="button"
                              onClick={async () => {
                                await KokoApiService.deleteMacro(m.name);
                                const updated = await KokoApiService.getMacros();
                                setMacros(updated);
                              }}
                              style={{ background: 'transparent', border: 'none', color: '#94A3B8', cursor: 'pointer', padding: 2 }}
                              title="Eliminar macro"
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        </div>
                      ))}
                      {macros.length === 0 && (
                        <span style={{ fontSize: 11, color: '#94A3B8', textAlign: 'center', padding: '6px 0' }}>
                          No hay macros registradas
                        </span>
                      )}
                    </div>
                  </>
                )}

                {/* Botón Salir / Cerrar Koko Asistente */}
                <div style={{ marginTop: 8, paddingTop: 6, borderTop: '1px solid #E2E8F0' }}>
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        const { invoke } = await import('@tauri-apps/api/core');
                        await invoke('exit_app');
                      } catch {
                        window.close();
                      }
                    }}
                    style={{
                      width: '100%',
                      padding: '6px 10px',
                      background: 'rgba(239, 68, 68, 0.06)',
                      border: '1px solid rgba(239, 68, 68, 0.2)',
                      borderRadius: 6,
                      color: '#EF4444',
                      fontSize: 11,
                      fontWeight: 700,
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 6,
                    }}
                    title="Cierra todas las ventanas y procesos de Koko Assistant"
                  >
                    <Power size={13} />
                    <span>Cerrar y Salir de Koko</span>
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* EXPANDABLE RESULT PANEL (Only shown when no drawer is open to prevent visual clutter) */}
          {activeDrawer === 'none' && showResultPanel && (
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
                <div className="loading-container" style={{ display: 'flex', flexDirection: 'column', gap: '10px', padding: '6px 0' }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <span style={{ fontSize: '12px', color: '#9CA3AF', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <Sparkles size={13} style={{ color: 'var(--accent-purple, #A855F7)' }} />
                      <span>Pensando respuesta...</span>
                    </span>
                    <button
                      type="button"
                      className="cancel-command-btn"
                      onClick={handleCancelActive}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                        background: 'rgba(239, 68, 68, 0.16)',
                        border: '1px solid rgba(239, 68, 68, 0.4)',
                        color: '#EF4444',
                        padding: '3px 8px',
                        borderRadius: '6px',
                        fontSize: '11px',
                        fontWeight: 700,
                        cursor: 'pointer',
                      }}
                      title="Cancelar comando en curso (Esc)"
                    >
                      <Square size={10} fill="#EF4444" />
                      <span>Cancelar (Esc)</span>
                    </button>
                  </div>
                  <div className="quick-dock-loading-shimmer" style={{ width: '85%' }} />
                  <div className="quick-dock-loading-shimmer" style={{ width: '65%' }} />
                </div>
              ) : (
                <>
                  {youtubeEmbedData && (
                    <YouTubeEmbedModal
                      data={youtubeEmbedData}
                      onClose={() => setYoutubeEmbedData(null)}
                      isEmbedded={true}
                    />
                  )}

                  <FormattedResultText
                    className="quick-dock-result-text"
                    text={response?.result_text || 'Comando ejecutado con éxito.'}
                  />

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

      {/* EXTENSIONS & APIS DRAWER */}
      <ExtensionsDrawer
        isOpen={activeDrawer === 'extensions'}
        onClose={() => {
          setActiveDrawer('none');
          updateExtCount();
        }}
        onTestYouTube={(data) => {
          setYoutubeEmbedData(data);
          setShowResultPanel(true);
          setActiveDrawer('none');
          setResponse({
            status: 'ok',
            result_text: `Reproduciendo "${data.title}" en el reproductor interactivo de YouTube.`,
            data: { youtube_embed: data },
            youtubeEmbed: data,
          });
        }}
      />
    </div>
  );
}
