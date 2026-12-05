export type ActionVisualCategory = 'file' | 'web' | 'youtube' | 'app' | 'system';

export interface ActionVisualData {
  category: ActionVisualCategory;
  op: string;
  title: string;
  sourceName?: string;
  sourceSub?: string;
  targetName?: string;
  targetSub?: string;
  itemLabel?: string;
  itemSub?: string;
  itemType?: 'image' | 'video' | 'code' | 'doc' | 'zip' | 'web' | 'app' | 'generic';
  actionUrl?: string;
  status: 'success' | 'executing' | 'error';
}

export interface FileTransferData {
  op: 'copy' | 'move' | 'delete' | 'rename';
  fileName: string;
  newFileName?: string;
  sourcePath: string;
  sourceFolder?: string;
  destPath: string;
  destFolder?: string;
  isDir?: boolean;
  sizeBytes?: number;
  status: 'success' | 'error' | 'pending';
}

export interface ExtensionConfigField {
  name: string;
  label: string;
  type: string;
  description?: string;
  default?: any;
  required?: boolean;
  options?: string[];
}

export interface ExtensionMetadata {
  id: string;
  name: string;
  description: string;
  icon: string;
  category: string;
  version: string;
  author: string;
  config_fields: ExtensionConfigField[];
  voice_triggers: string[];
}

export interface ExtensionItem {
  metadata: ExtensionMetadata;
  enabled: boolean;
  configured: boolean;
  config: Record<string, any>;
}

export interface YouTubeEmbedData {
  videoId: string;
  embedUrl: string;
  title: string;
  channel?: string;
  url: string;
}

export interface ProcessInputResponse {
  status: 'ok' | 'error';
  result_text?: string;
  data?: Record<string, unknown>;
  debug_steps?: Array<Record<string, unknown>>;
  transfer?: FileTransferData;
  visualAction?: ActionVisualData;
  youtubeEmbed?: YouTubeEmbedData;
  popup?: string;
  /** Dangerous action pending confirmation (see confirmAction). */
  confirmation?: PendingConfirmation;
  /** Map to draw in the island (maps plugin). */
  map?: import('../island/MapView').MapData;
  error?: string;
}

export interface PendingConfirmation {
  id: string;
  tool: string;
  title: string;
  detail: string;
  confirm_label: string;
}

export interface MacroData {
  name: string;
  description?: string;
  triggers: string[];
  commands: string[];
  enabled?: boolean;
}

export interface SessionItem {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
  date_str: string;
  turn_count: number;
  preview?: string;
}

export interface UserProfile {
  id: string;
  name: string;
  icon?: string;
  description?: string;
  system_prompt?: string;
  voice_id?: string;
  voice_rate?: number;
  verbosity?: 'concise' | 'normal' | 'detailed';
  ultra_mode?: boolean;
  core_memory?: string;
  active_extensions?: string[];
  is_active?: boolean;
}

export interface StatusResponse {
  status: 'ok' | 'error';
  mode?: string;
  ultra_mode?: boolean;
  auto_ultra?: boolean;
  gaming_mode?: boolean;
  language?: string;
  stt_model?: string;
  verbosity?: string;
  fs_scope?: string;
  stt_model_gaming?: string;
  wakeword_mode?: boolean;
  telemetry?: Record<string, unknown>;
  macros_count?: number;
  macros?: MacroData[];
  core_memory?: string;
  active_profile?: UserProfile;
  profiles?: UserProfile[];
  last_voice_event?: {
    id?: number;
    type?: string;
    phrase?: string;
    prompt?: string;
    query?: string;
    result_text?: string;
    success?: boolean;
    youtube_embed?: YouTubeEmbedData;
    transfer?: FileTransferData;
    timestamp?: number;
  };
  audio_telemetry?: {
    rms?: number;
    threshold?: number;
    is_speech?: boolean;
    wakeword_loaded?: boolean;
  };
  error?: string;
}

/** EdgeTTS neural voice names — synthesized by the backend daemon. */
export const EDGE_TTS_VOICES = [
  'en-GB-RyanNeural',
  'en-GB-ThomasNeural',
  'en-US-BrianMultilingualNeural',
  'en-US-AndrewMultilingualNeural',
  'es-ES-AlvaroNeural',
  'es-ES-ElviraNeural',
  'es-MX-DaliaNeural',
  'es-AR-ElenaNeural',
  'en-US-ChristopherNeural',
];

/** Returns true when the voice string identifies an EdgeTTS neural voice. */
export function isEdgeTtsVoice(voice: string): boolean {
  return EDGE_TTS_VOICES.includes(voice) || voice.endsWith('Neural');
}

// ---------------------------------------------------------------------------
// Authentication against the local daemon (see src/koko/service/ipc_auth.py).
// The daemon writes a session token to ~/.koko/ipc_token; in Tauri we read it
// with the `ipc_token` command. In a plain browser (Vite dev) it can be set
// with localStorage.setItem('koko_ipc_token', '<token>').
// ---------------------------------------------------------------------------
let tokenPromise: Promise<string | null> | null = null;

async function loadIpcToken(): Promise<string | null> {
  if ('__TAURI_INTERNALS__' in window) {
    try {
      const { invoke } = await import('@tauri-apps/api/core');
      return (await invoke<string | null>('ipc_token')) ?? null;
    } catch {
      return null;
    }
  }
  return localStorage.getItem('koko_ipc_token');
}

function getIpcToken(): Promise<string | null> {
  tokenPromise ??= loadIpcToken();
  return tokenPromise;
}

/** fetch against the daemon with `Authorization: Bearer`. On a 401, retries once with a fresh token. */
export async function kokoFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const withAuth = async () => {
    const token = await getIpcToken();
    const headers = new Headers(init.headers);
    if (token) headers.set('Authorization', `Bearer ${token}`);
    return fetch(input, { ...init, headers });
  };
  let resp = await withAuth();
  if (resp.status === 401) {
    tokenPromise = null; // the daemon may have restarted with a new token
    resp = await withAuth();
  }
  return resp;
}

export class KokoApiService {
  static baseUrl = 'http://127.0.0.1:8765';

  /** Returns true if the daemon is reachable. */
  public static async ping(): Promise<boolean> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/ping`, {
        method: 'GET',
        signal: AbortSignal.timeout(2500),
      });
      if (resp.ok) return true;
    } catch {
      try {
        const altUrl = this.baseUrl.includes('127.0.0.1')
          ? 'http://localhost:8765'
          : 'http://127.0.0.1:8765';
        const resp2 = await fetch(`${altUrl}/api/ping`, {
          method: 'GET',
          signal: AbortSignal.timeout(2000),
        });
        if (resp2.ok) {
          this.baseUrl = altUrl;
          return true;
        }
      } catch {
        // ignore
      }
    }
    return false;
  }

  /**
   * Send a text query to Koko and get a response.
   * @param verbosity  "concise" | "detailed" — forwarded to the AI layer
   */
  public static async processInput(
    text: string,
    verbosity?: string
  ): Promise<ProcessInputResponse> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/process_input`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: 'process_input',
          payload: { text, ...(verbosity ? { verbosity } : {}) },
        }),
        signal: AbortSignal.timeout(60000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch (err) {
      console.warn('[KokoAPI] processInput failed, using fallback mock:', err);
    }

    // IPC server offline — dev preview mock
    return new Promise((resolve) => {
      setTimeout(() => {
        resolve({
          status: 'ok',
          result_text: `[OFFLINE] Procesado: "${text}"`,
          data: { intent: 'general_chat' },
          debug_steps: [
            { step: 'language_detection', language: 'es' },
            { step: 'ai_routing', target_layer: 'base', complexity: 0.3 },
            { step: 'intent_parsed', intent: 'general_chat', confidence: 0.9 },
          ],
        });
      }, 800);
    });
  }

  /** Approves or rejects a dangerous action left pending by processInput. */
  public static async confirmAction(id: string, approved: boolean): Promise<ProcessInputResponse> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/confirm_action`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'confirm_action', payload: { id, approved } }),
        signal: AbortSignal.timeout(60000),
      });
      return await response.json();
    } catch (err) {
      return { status: 'error', error: String(err), result_text: 'No he podido contactar con Koko.' };
    }
  }

  /**
   * Cancel an in-progress command or query.
   */
  public static async cancelQuery(): Promise<boolean> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/cancel`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'cancel' }),
        signal: AbortSignal.timeout(3000),
      });
      if (response.ok) {
        return true;
      }
    } catch (err) {
      console.warn('[KokoAPI] cancelQuery failed:', err);
    }
    return false;
  }

  public static async getStatus(): Promise<StatusResponse> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/get_status`, {
        method: 'GET',
        signal: AbortSignal.timeout(2000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch {
      // Fallback
    }
    return {
      status: 'ok',
      mode: 'quality',
      ultra_mode: false,
      telemetry: { stt_latency_ms: 120, nlu_latency_ms: 250 },
      macros: [],
    };
  }

  public static async getCoreMemory(): Promise<string> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/core_memory`, {
        method: 'GET',
        signal: AbortSignal.timeout(3000),
      });
      if (response.ok) {
        const data = await response.json();
        return data.core_memory || '';
      }
    } catch {
      // Fallback to localStorage
    }
    return localStorage.getItem('koko_core_memory') || '';
  }

  public static async updateCoreMemory(memory: string): Promise<boolean> {
    localStorage.setItem('koko_core_memory', memory);
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/core_memory`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ memory }),
        signal: AbortSignal.timeout(3000),
      });
      return response.ok;
    } catch (err) {
      console.warn('[KokoAPI] updateCoreMemory failed:', err);
      return true;
    }
  }

  /**
   * Toggles or sets Ultra Mode (pure LLM classification).
   */
  public static async toggleUltraMode(enabled?: boolean): Promise<{ status: string; ultra_mode: boolean }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/toggle_ultra_mode`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'toggle_ultra_mode', payload: { enabled } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch (err) {
      console.warn('[KokoAPI] toggleUltraMode failed:', err);
    }
    return { status: 'ok', ultra_mode: enabled ?? true };
  }

  /**
   * Toggles or sets Auto-Ultra (automatic silent Ultra Mode on complex/subordinate queries).
   */
  public static async toggleAutoUltra(enabled?: boolean): Promise<{ status: string; auto_ultra: boolean }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/toggle_auto_ultra`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'toggle_auto_ultra', payload: { enabled } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch (err) {
      console.warn('[KokoAPI] toggleAutoUltra failed:', err);
    }
    return { status: 'ok', auto_ultra: enabled ?? true };
  }

  /**
   * Toggles or sets Gaming Mode (minimal CPU/GPU consumption mode).
   */
  public static async toggleGamingMode(enabled?: boolean): Promise<{ status: string; gaming_mode: boolean; mode: string }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/toggle_gaming_mode`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'toggle_gaming_mode', payload: { enabled } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch (err) {
      console.warn('[KokoAPI] toggleGamingMode failed:', err);
    }
    return { status: 'ok', gaming_mode: enabled ?? true, mode: enabled ? 'gaming' : 'quality' };
  }

  /**
   * Updates Gaming Mode configuration fields (e.g. stt_model_gaming).
   * Changes are applied live and persisted to config.yaml.
   */
  public static async updateGamingConfig(fields: { stt_model_gaming?: string }): Promise<{ status: string; updated?: Record<string, string> }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/update_gaming_config`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'update_gaming_config', payload: fields }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch (err) {
      console.warn('[KokoAPI] updateGamingConfig failed:', err);
    }
    return { status: 'ok', updated: fields as Record<string, string> };
  }

  /**
   * Toggles or sets Wakeword Standby Mode (low-power wake word gating).
   */
  public static async toggleWakewordMode(enabled?: boolean): Promise<{ status: string; wakeword_mode: boolean }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/toggle_wakeword_mode`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'toggle_wakeword_mode', payload: { enabled } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch (err) {
      console.warn('[KokoAPI] toggleWakewordMode failed:', err);
    }
    return { status: 'ok', wakeword_mode: enabled ?? true };
  }

  /**
   * Fetch all registered macros from the daemon.
   */
  public static async getMacros(): Promise<MacroData[]> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/macros`, {
        method: 'GET',
        signal: AbortSignal.timeout(3000),
      });
      if (response.ok) {
        const data = await response.json();
        return data.macros || [];
      }
    } catch (err) {
      console.warn('[KokoAPI] getMacros failed:', err);
    }
    return [];
  }

  /**
   * Add or update a user macro.
   */
  public static async saveMacro(macro: MacroData, originalName?: string): Promise<boolean> {
    try {
      const payload: Record<string, unknown> = { ...macro };
      if (originalName) {
        payload.original_name = originalName;
      }
      const response = await kokoFetch(`${this.baseUrl}/api/macros`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'macros', payload }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const json = await response.json();
        return json.status === 'ok';
      }
    } catch (err) {
      console.warn('[KokoAPI] saveMacro failed:', err);
    }
    return false;
  }

  /**
   * Delete a user macro by name.
   */
  public static async deleteMacro(name: string): Promise<boolean> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/macros`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'macros', payload: { action: 'delete', name } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const json = await response.json();
        return json.status === 'ok';
      }
    } catch (err) {
      console.warn('[KokoAPI] deleteMacro failed:', err);
    }
    return false;
  }

  /**
   * Get all stored conversation sessions and the active session ID.
   */
  public static async getSessions(): Promise<{ sessions: SessionItem[]; activeSessionId?: string }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/sessions`, {
        method: 'GET',
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const data = await response.json();
        return {
          sessions: data.sessions || [],
          activeSessionId: data.active_session_id,
        };
      }
    } catch (err) {
      console.warn('[KokoAPI] getSessions failed:', err);
    }
    return { sessions: [] };
  }

  /**
   * Create a new conversation session.
   */
  public static async createSession(title?: string): Promise<{ success: boolean; sessionId?: string; title?: string }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/sessions/new`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'sessions', payload: { action: 'create', title } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const data = await response.json();
        return {
          success: data.status === 'ok',
          sessionId: data.active_session_id || data.session?.id,
          title: data.session?.title,
        };
      }
    } catch (err) {
      console.warn('[KokoAPI] createSession failed:', err);
    }
    return { success: false };
  }

  /**
   * Restore an existing conversation session by ID or date query.
   */
  public static async restoreSession(sessionId: string): Promise<{ success: boolean; session?: SessionItem }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/sessions/restore`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'sessions', payload: { action: 'restore', session_id: sessionId } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const data = await response.json();
        return {
          success: data.status === 'ok',
          session: data.session,
        };
      }
    } catch (err) {
      console.warn('[KokoAPI] restoreSession failed:', err);
    }
    return { success: false };
  }

  /**
   * Delete a conversation session by ID.
   */
  public static async deleteSession(sessionId: string): Promise<boolean> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/sessions/${sessionId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'sessions', payload: { action: 'delete', session_id: sessionId } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const data = await response.json();
        return data.status === 'ok';
      }
    } catch (err) {
      console.warn('[KokoAPI] deleteSession failed:', err);
    }
    return false;
  }

  /**
   * Get configured custom wakewords.
   */
  public static async getWakewords(): Promise<string[]> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/wakewords`, {
        method: 'GET',
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const data = await response.json();
        return data.wakewords || [];
      }
    } catch (err) {
      console.warn('[KokoAPI] getWakewords failed:', err);
    }
    return ["koko", "oye koko", "hey koko", "asistente"];
  }

  /**
   * Set and persist custom wakewords.
   */
  public static async setWakewords(wakewords: string[]): Promise<boolean> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/wakewords`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'wakewords', payload: { wakewords } }),
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok) {
        const data = await response.json();
        return data.status === 'ok';
      }
    } catch (err) {
      console.warn('[KokoAPI] setWakewords failed:', err);
    }
    return false;
  }

  /**
   * Trigger dynamic microphone noise floor calibration.
   */
  public static async calibrateMic(): Promise<{ success: boolean; threshold?: number; message?: string }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/calibrate_mic`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'calibrate_mic', payload: {} }),
        signal: AbortSignal.timeout(10000),
      });
      if (response.ok) {
        const data = await response.json();
        return {
          success: data.status === 'ok',
          threshold: data.threshold,
          message: data.message,
        };
      }
    } catch (err) {
      console.warn('[KokoAPI] calibrateMic failed:', err);
    }
    return { success: false };
  }

  /**
   * Synthesize text using EdgeTTS neural voices via the backend daemon.
   * Returns a blob object URL (audio/wav) ready to pass to `new Audio(url).play()`,
   * or null if the daemon is unreachable / synthesis fails.
   */
  public static async synthesizeTts(text: string, voice: string): Promise<string | null> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'tts', payload: { text, voice } }),
        signal: AbortSignal.timeout(20000),
      });
      if (response.ok) {
        const json = await response.json();
        if (json.status === 'ok' && json.audio_base64) {
          const binary = atob(json.audio_base64);
          const bytes = new Uint8Array(binary.length);
          for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
          const blob = new Blob([bytes], { type: 'audio/wav' });
          return URL.createObjectURL(blob);
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] synthesizeTts failed:', err);
    }
    return null;
  }

  public static async transcribeAudio(audioBlob: Blob, language?: string): Promise<string> {
    try {
      const base64Promise = new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onloadend = () => {
          const res = reader.result as string;
          const b64 = res.includes(',') ? res.split(',')[1] : res;
          resolve(b64);
        };
        reader.onerror = reject;
        reader.readAsDataURL(audioBlob);
      });
      const audio_base64 = await base64Promise;
      const targetLang = language || localStorage.getItem('koko_stt_language') || 'es';

      const response = await kokoFetch(`${this.baseUrl}/api/stt`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'stt', payload: { audio_base64, language: targetLang } }),
        signal: AbortSignal.timeout(15000),
      });

      if (response.ok) {
        const json = await response.json();
        if (json.status === 'ok' && json.text) {
          return json.text;
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] transcribeAudio failed:', err);
    }
    return '';
  }

  /**
   * Update assistant configuration (language, stt_model, verbosity, fs_scope).
   */
  public static async updateAssistantConfig(config: {
    language?: string;
    stt_model?: string;
    verbosity?: string;
    fs_scope?: string;
  }): Promise<{ status: string; updated?: any }> {
    try {
      const response = await kokoFetch(`${this.baseUrl}/api/update_assistant_config`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'update_assistant_config', payload: config }),
        signal: AbortSignal.timeout(3000),
      });
      if (response.ok) {
        return await response.json();
      }
    } catch (err) {
      console.warn('[KokoAPI] updateAssistantConfig failed:', err);
    }
    return { status: 'ok', updated: config };
  }
  /**
   * Reset WebView2 microphone permission cache via the Tauri backend.
   * This deletes the stored permission decision so that WebView2 will
   * re-prompt the user on the next app launch.
   * Returns `true` if the Preferences file was successfully removed.
   */
  public static async resetMicPermissions(): Promise<boolean> {
    try {
      const { invoke } = await import('@tauri-apps/api/core');
      const result = await invoke<boolean>('reset_mic_permissions');
      return result;
    } catch (err) {
      console.warn('[KokoAPI] resetMicPermissions failed:', err);
      return false;
    }
  }

  // ── Extensions API ────────────────────────────────────────────────────────
  public static async listExtensions(): Promise<ExtensionItem[]> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/extensions`, {
        method: 'GET',
        headers: { 'Content-Type': 'application/json' },
        signal: AbortSignal.timeout(5000),
      });
      if (resp.ok) {
        const json = await resp.json();
        if (json.status === 'ok' && Array.isArray(json.extensions)) {
          return json.extensions;
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] listExtensions failed:', err);
    }
    return [];
  }

  public static async toggleExtension(id: string, enabled?: boolean): Promise<boolean> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/extensions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: 'extensions',
          payload: { action: 'toggle', id, enabled },
        }),
        signal: AbortSignal.timeout(5000),
      });
      if (resp.ok) {
        const json = await resp.json();
        if (json.status === 'ok' && typeof json.enabled === 'boolean') {
          return json.enabled;
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] toggleExtension failed:', err);
    }
    return false;
  }

  public static async configureExtension(id: string, config: Record<string, any>): Promise<ExtensionItem | null> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/extensions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: 'extensions',
          payload: { action: 'configure', id, config },
        }),
        signal: AbortSignal.timeout(5000),
      });
      if (resp.ok) {
        const json = await resp.json();
        if (json.status === 'ok' && json.extension) {
          return json.extension;
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] configureExtension failed:', err);
    }
    return null;
  }

  public static async testExtension(id: string): Promise<{ success: boolean; message: string }> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/extensions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: 'extensions',
          payload: { action: 'test', id },
        }),
        signal: AbortSignal.timeout(12000),
      });
      if (resp.ok) {
        const json = await resp.json();
        return {
          success: json.success !== false && json.status !== 'error',
          message: json.message || (json.success ? 'Conexión exitosa' : 'Error en la conexión'),
        };
      }
    } catch (err: any) {
      console.warn('[KokoAPI] testExtension failed:', err);
      return { success: false, message: `Error de red: ${err.message || err}` };
    }
    return { success: false, message: 'No se pudo conectar con el servicio' };
  }

  public static async stopAudio(): Promise<boolean> {

    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/stop_audio`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'stop_audio' }),
        signal: AbortSignal.timeout(3000),
      });
      if (resp.ok) {
        const json = await resp.json();
        return json.status === 'ok';
      }
    } catch (err) {
      console.warn('[KokoAPI] stopAudio failed:', err);
    }
    return false;
  }

  public static async openUrl(url: string): Promise<boolean> {
    if (!url) return false;
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/open_url`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'open_url', url }),
        signal: AbortSignal.timeout(4000),
      });
      if (resp.ok) {
        const json = await resp.json();
        return json.status === 'ok';
      }
    } catch (err) {
      console.warn('[KokoAPI] openUrl failed:', err);
    }
    return false;
  }

  /**
   * Fetches all user AI profiles and active profile.
   */
  public static async getProfiles(): Promise<{ profiles: UserProfile[]; active_profile?: UserProfile }> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/profiles`, {
        method: 'GET',
        signal: AbortSignal.timeout(3000),
      });
      if (resp.ok) {
        const json = await resp.json();
        if (json.status === 'ok') {
          return { profiles: json.profiles || [], active_profile: json.active_profile };
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] getProfiles failed:', err);
    }
    return { profiles: [] };
  }

  /**
   * Sets the active AI profile.
   */
  public static async setActiveProfile(profileId: string): Promise<UserProfile | null> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/set_active_profile`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'set_active_profile', profile_id: profileId }),
        signal: AbortSignal.timeout(3000),
      });
      if (resp.ok) {
        const json = await resp.json();
        if (json.status === 'ok') {
          return json.active_profile || null;
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] setActiveProfile failed:', err);
    }
    return null;
  }

  /**
   * Creates or updates an AI profile.
   */
  public static async saveProfile(profile: Partial<UserProfile>): Promise<UserProfile | null> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/save_profile`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'save_profile', profile }),
        signal: AbortSignal.timeout(3000),
      });
      if (resp.ok) {
        const json = await resp.json();
        if (json.status === 'ok') {
          return json.profile || null;
        }
      }
    } catch (err) {
      console.warn('[KokoAPI] saveProfile failed:', err);
    }
    return null;
  }

  /**
   * Deletes an AI profile.
   */
  public static async deleteProfile(profileId: string): Promise<boolean> {
    try {
      const resp = await kokoFetch(`${this.baseUrl}/api/delete_profile`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'delete_profile', profile_id: profileId }),
        signal: AbortSignal.timeout(3000),
      });
      if (resp.ok) {
        const json = await resp.json();
        return json.status === 'ok' && json.deleted;
      }
    } catch (err) {
      console.warn('[KokoAPI] deleteProfile failed:', err);
    }
    return false;
  }
}

export { KokoApiService as KokoAPI };
export const kokoApi = KokoApiService;



