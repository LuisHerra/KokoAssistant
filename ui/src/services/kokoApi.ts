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

export interface ProcessInputResponse {
  status: 'ok' | 'error';
  result_text?: string;
  data?: Record<string, unknown>;
  debug_steps?: Array<Record<string, unknown>>;
  transfer?: FileTransferData;
  visualAction?: ActionVisualData;
  error?: string;
}

export interface StatusResponse {
  status: 'ok' | 'error';
  mode?: string;
  telemetry?: Record<string, unknown>;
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

export class KokoApiService {
  static baseUrl = 'http://127.0.0.1:8765';

  /** Returns true if the daemon is reachable. */
  public static async ping(): Promise<boolean> {
    try {
      const resp = await fetch(`${this.baseUrl}/api/ping`, {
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
      const response = await fetch(`${this.baseUrl}/api/process_input`, {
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

  public static async getStatus(): Promise<StatusResponse> {
    try {
      const response = await fetch(`${this.baseUrl}/api/get_status`, {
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
      telemetry: { stt_latency_ms: 120, nlu_latency_ms: 250 },
    };
  }

  /**
   * Synthesize text using EdgeTTS neural voices via the backend daemon.
   * Returns a blob object URL (audio/wav) ready to pass to `new Audio(url).play()`,
   * or null if the daemon is unreachable / synthesis fails.
   */
  public static async synthesizeTts(text: string, voice: string): Promise<string | null> {
    try {
      const response = await fetch(`${this.baseUrl}/api/tts`, {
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

  public static async transcribeAudio(audioBlob: Blob): Promise<string> {
    try {
      const buffer = await audioBlob.arrayBuffer();
      const bytes = new Uint8Array(buffer);
      let binary = '';
      for (let i = 0; i < bytes.byteLength; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      const audio_base64 = btoa(binary);

      const response = await fetch(`${this.baseUrl}/api/stt`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'stt', payload: { audio_base64 } }),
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
}
