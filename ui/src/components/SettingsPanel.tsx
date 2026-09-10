import React, { useState, useEffect } from 'react';
import { X, Mic, Cpu, Globe, FolderLock, Volume2, ShieldCheck, MessageSquare, Zap, PlayCircle, Plus, Trash2, Gamepad2 } from 'lucide-react';
import { KokoApiService, MacroData } from '../services/kokoApi';

interface SettingsPanelProps {
  isOpen: boolean;
  onClose: () => void;
}

export const SettingsPanel: React.FC<SettingsPanelProps> = ({ isOpen, onClose }) => {
  const [sttModel, setSttModel] = useState<string>(() => localStorage.getItem('koko_stt_model') || 'medium');
  const [language, setLanguage] = useState<string>(() => localStorage.getItem('koko_stt_language') || 'es');
  const [verbosity, setVerbosity] = useState<string>(() => localStorage.getItem('koko_verbosity') || 'concise');
  const [fsScope, setFsScope] = useState<string>(() => localStorage.getItem('koko_fs_scope') || 'extended');
  const [wakeword, setWakeword] = useState<boolean>(true);
  const [ttsVoice, setTtsVoice] = useState<string>(() => localStorage.getItem('koko_tts_voice') || 'es-ES-AlvaroNeural');
  const [voiceAuth, setVoiceAuth] = useState<boolean>(false);
  const [ultraMode, setUltraMode] = useState<boolean>(false);
  const [autoUltra, setAutoUltra] = useState<boolean>(true);
  const [gamingMode, setGamingMode] = useState<boolean>(false);
  const [sttModelGaming, setSttModelGaming] = useState<string>('small');
  const [macros, setMacros] = useState<MacroData[]>([]);
  const [newMacroName, setNewMacroName] = useState<string>('');
  const [newMacroTriggers, setNewMacroTriggers] = useState<string>('');
  const [newMacroCommands, setNewMacroCommands] = useState<string>('');
  const [showAddMacro, setShowAddMacro] = useState<boolean>(false);
  const [availableVoices, setAvailableVoices] = useState<SpeechSynthesisVoice[]>([]);

  useEffect(() => {
    if (isOpen) {
      KokoApiService.getStatus().then((st) => {
        if (st.language) {
          setLanguage(st.language);
          localStorage.setItem('koko_stt_language', st.language);
        }
        if (st.stt_model) {
          setSttModel(st.stt_model);
          localStorage.setItem('koko_stt_model', st.stt_model);
        }
        if (st.verbosity) {
          setVerbosity(st.verbosity);
          localStorage.setItem('koko_verbosity', st.verbosity);
        }
        if (st.fs_scope) {
          setFsScope(st.fs_scope);
          localStorage.setItem('koko_fs_scope', st.fs_scope);
        }
        if (st.ultra_mode !== undefined) {
          setUltraMode(st.ultra_mode);
        }
        if (st.auto_ultra !== undefined) {
          setAutoUltra(st.auto_ultra);
        }
        if (st.gaming_mode !== undefined) {
          setGamingMode(st.gaming_mode);
        }
        if (st.stt_model_gaming) {
          setSttModelGaming(st.stt_model_gaming);
        }
        if (st.macros) {
          setMacros(st.macros);
        }
      });
      KokoApiService.getMacros().then((m) => {
        if (m && m.length > 0) setMacros(m);
      });
    }
  }, [isOpen]);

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

  if (!isOpen) return null;


  return (
    <div
      style={{
        position: 'fixed',
        top: 0,
        right: 0,
        width: '360px',
        height: '100vh',
        backgroundColor: 'var(--bg-elevated)',
        borderLeft: '1px solid var(--border)',
        zIndex: 40,
        boxShadow: '-8px 0 32px rgba(0, 0, 0, 0.6)',
        display: 'flex',
        flexDirection: 'column',
        backdropFilter: 'blur(16px)',
        animation: 'slideInRight 0.3s ease-out',
      }}
    >
      {/* Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '1.5rem',
          borderBottom: '1px solid var(--border)',
        }}
      >
        <h2 style={{ fontSize: '1.1rem', fontWeight: 600, color: 'var(--fg)' }}>
          Ajustes de Koko
        </h2>
        <button
          onClick={onClose}
          style={{
            background: 'transparent',
            border: 'none',
            color: 'var(--fg-muted)',
            cursor: 'pointer',
            padding: '4px',
          }}
        >
          <X size={20} />
        </button>
      </div>

      {/* Settings Body */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '1.5rem', display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
        
        {/* STT Whisper Model Selection */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Mic size={16} /> Modelo de Reconocimiento (STT)
          </label>
          <select
            value={sttModel}
            onChange={async (e) => {
              const val = e.target.value;
              setSttModel(val);
              localStorage.setItem('koko_stt_model', val);
              await KokoApiService.updateAssistantConfig({ stt_model: val });
            }}
            style={{
              backgroundColor: 'var(--bg)',
              border: '1px solid var(--border)',
              borderRadius: '6px',
              padding: '0.6rem',
              color: 'var(--fg)',
              outline: 'none',
            }}
          >
            <option value="medium">Whisper Medium (Recomendado - Mayor Calidad)</option>
            <option value="large-v3-turbo">Whisper Large-v3 Turbo (Máxima Precisión)</option>
            <option value="small">Whisper Small (Balanceado)</option>
            <option value="base">Whisper Base (Ligero)</option>
            <option value="tiny">Whisper Tiny (Rápido / Bajo consumo)</option>
          </select>
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)' }}>
            Modelos más pesados ofrecen transcripciones significativamente más precisas.
          </span>
        </div>

        {/* Language Selection */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Globe size={16} /> Idioma de Transcripción (STT) y Asistente
          </label>
          <select
            value={language}
            onChange={async (e) => {
              const val = e.target.value;
              setLanguage(val);
              localStorage.setItem('koko_stt_language', val);
              window.dispatchEvent(new CustomEvent('koko_stt_language_changed', { detail: val }));
              await KokoApiService.updateAssistantConfig({ language: val });
            }}
            style={{
              backgroundColor: 'var(--bg)',
              border: '1px solid var(--border)',
              borderRadius: '6px',
              padding: '0.6rem',
              color: 'var(--fg)',
              outline: 'none',
            }}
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
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)', lineHeight: 1.35 }}>
            Fija un idioma específico para máxima velocidad y precisión, o elige Automático para detectar cualquier lengua hablada.
          </span>
        </div>

        {/* Voice Conciseness / Verbosity */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <MessageSquare size={16} /> Estilo de Respuesta por Voz
          </label>
          <select
            value={verbosity}
            onChange={async (e) => {
              const val = e.target.value;
              setVerbosity(val);
              localStorage.setItem('koko_verbosity', val);
              await KokoApiService.updateAssistantConfig({ verbosity: val });
            }}
            style={{
              backgroundColor: 'var(--bg)',
              border: '1px solid var(--border)',
              borderRadius: '6px',
              padding: '0.6rem',
              color: 'var(--fg)',
              outline: 'none',
            }}
          >
            <option value="concise">Concisa para Voz (1-2 frases - Recomendado)</option>
            <option value="detailed">Detallada / Explicativa</option>
          </select>
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)' }}>
            Favorece respuestas cortas y directas al grano ideales para lectura por voz.
          </span>
        </div>

        {/* Filesystem Scope */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <FolderLock size={16} /> Alcance de Permisos de Archivos
          </label>
          <select
            value={fsScope}
            onChange={async (e) => {
              const val = e.target.value;
              setFsScope(val);
              localStorage.setItem('koko_fs_scope', val);
              await KokoApiService.updateAssistantConfig({ fs_scope: val });
            }}
            style={{
              backgroundColor: 'var(--bg)',
              border: '1px solid var(--border)',
              borderRadius: '6px',
              padding: '0.6rem',
              color: 'var(--fg)',
              outline: 'none',
            }}
          >
            <option value="extended">Extendido (Directorio personal del usuario)</option>
            <option value="restricted">Restringido (Rutas autorizadas en config)</option>
          </select>
        </div>

        {/* TTS Voice */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Volume2 size={16} /> Voz Sintetizada (TTS)
          </label>
          <select
            value={ttsVoice}
            onChange={(e) => {
              const newV = e.target.value;
              setTtsVoice(newV);
              localStorage.setItem('koko_tts_voice', newV);
            }}
            style={{
              backgroundColor: 'var(--bg)',
              border: '1px solid var(--border)',
              borderRadius: '6px',
              padding: '0.6rem',
              color: 'var(--fg)',
              outline: 'none',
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
            <optgroup label="Voces del Sistema (Instaladas)">
              {availableVoices.length > 0 ? (
                availableVoices.map((v) => (
                  <option key={v.name} value={v.name}>
                    {v.name} ({v.lang})
                  </option>
                ))
              ) : (
                <option value="default">Voz por defecto del sistema</option>
              )}
            </optgroup>
          </select>
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)' }}>
            Selecciona la voz deseada para las respuestas leídas del asistente.
          </span>
        </div>

        {/* Modo Silencioso (Desactivar TTS) */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem', padding: '0.75rem', backgroundColor: 'rgba(239, 68, 68, 0.08)', borderRadius: '8px', border: '1px solid rgba(239, 68, 68, 0.25)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <label style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--fg)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Volume2 size={16} color="#EF4444" /> Modo Silencioso (Desactivar TTS)
            </label>
            <input
              type="checkbox"
              checked={localStorage.getItem('koko_tts_muted') === 'true'}
              onChange={(e) => {
                const nextVal = e.target.checked;
                localStorage.setItem('koko_tts_muted', nextVal ? 'true' : 'false');
                window.dispatchEvent(new Event('koko_tts_muted_changed'));
              }}
              style={{ accentColor: '#EF4444', cursor: 'pointer', transform: 'scale(1.15)' }}
            />
          </div>
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)', lineHeight: 1.35 }}>
            Koko nunca responderá hablando por voz; todas las respuestas se mostrarán únicamente en texto en la interfaz.
          </span>
        </div>


        {/* Wakeword Toggle */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Cpu size={16} /> Escucha Continua (Wakeword)
          </label>
          <input
            type="checkbox"
            checked={wakeword}
            onChange={(e) => setWakeword(e.target.checked)}
            style={{ accentColor: 'var(--accent-purple)', cursor: 'pointer' }}
          />
        </div>

        {/* Voice Auth Toggle */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <ShieldCheck size={16} /> Confirmación por Voz
          </label>
          <input
            type="checkbox"
            checked={voiceAuth}
            onChange={(e) => setVoiceAuth(e.target.checked)}
            style={{ accentColor: 'var(--accent-purple)', cursor: 'pointer' }}
          />
        </div>

        {/* Modo Ultra Toggle */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem', padding: '0.75rem', backgroundColor: 'rgba(168, 85, 247, 0.08)', borderRadius: '8px', border: '1px solid rgba(168, 85, 247, 0.25)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <label style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--fg)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Zap size={16} color="var(--accent-purple, #A855F7)" /> Modo Ultra (NLU LLM Puro)
            </label>
            <input
              type="checkbox"
              checked={ultraMode}
              onChange={async (e) => {
                const nextVal = e.target.checked;
                setUltraMode(nextVal);
                await KokoApiService.toggleUltraMode(nextVal);
              }}
              style={{ accentColor: 'var(--accent-purple, #A855F7)', cursor: 'pointer', transform: 'scale(1.15)' }}
            />
          </div>
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)', lineHeight: 1.35 }}>
            Omite el pattern matching rápido y consulta siempre a la IA clasificadora. Mayor resiliencia ante variaciones fonéticas, frases ambiguas y comandos complejos.
          </span>
        </div>

        {/* Auto-Ultra Toggle (Activación Inteligente en Consultas Complejas) */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem', padding: '0.75rem', backgroundColor: 'rgba(59, 130, 246, 0.08)', borderRadius: '8px', border: '1px solid rgba(59, 130, 246, 0.25)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <label style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--fg)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Cpu size={16} color="#3B82F6" /> Auto-Ultra (Consultas Complejas)
            </label>
            <input
              type="checkbox"
              checked={autoUltra}
              onChange={async (e) => {
                const nextVal = e.target.checked;
                setAutoUltra(nextVal);
                await KokoApiService.toggleAutoUltra(nextVal);
              }}
              style={{ accentColor: '#3B82F6', cursor: 'pointer', transform: 'scale(1.15)' }}
            />
          </div>
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)', lineHeight: 1.35 }}>
            Detecta automáticamente oraciones subordinadas, condicionales, ambiguas o extensas mediante el analizador sintáctico y consulta temporalmente al modelo inteligente sin intervención manual.
          </span>
        </div>

        {/* Gaming Mode */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem', padding: '0.75rem', backgroundColor: 'rgba(34, 197, 94, 0.08)', borderRadius: '8px', border: '1px solid rgba(34, 197, 94, 0.25)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <label style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--fg)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Gamepad2 size={16} color="#22C55E" /> Modo Gaming (Bajo Consumo)
            </label>
            <input
              type="checkbox"
              checked={gamingMode}
              onChange={async (e) => {
                const nextVal = e.target.checked;
                setGamingMode(nextVal);
                await KokoApiService.toggleGamingMode(nextVal);
              }}
              style={{ accentColor: '#22C55E', cursor: 'pointer', transform: 'scale(1.15)' }}
            />
          </div>
          <span style={{ fontSize: '0.75rem', color: 'var(--fg-muted)', lineHeight: 1.35 }}>
            Reduce el consumo de CPU/GPU al mínimo mientras juegas. Usa NLU en la nube (Groq/Gemini) y un modelo STT más ligero en lugar de los modelos locales.
          </span>

          {/* STT Gaming Model selector */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem', marginTop: '0.5rem', paddingTop: '0.5rem', borderTop: '1px solid rgba(34, 197, 94, 0.2)' }}>
            <label style={{ fontSize: '0.78rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <Mic size={13} /> Modelo STT en Gaming Mode
            </label>
            <select
              value={sttModelGaming}
              onChange={async (e) => {
                const val = e.target.value;
                setSttModelGaming(val);
                await KokoApiService.updateGamingConfig({ stt_model_gaming: val });
              }}
              style={{
                backgroundColor: 'var(--bg)',
                border: '1px solid rgba(34, 197, 94, 0.35)',
                borderRadius: '6px',
                padding: '0.5rem',
                color: 'var(--fg)',
                outline: 'none',
                fontSize: '0.82rem',
              }}
            >
              <option value="tiny">Whisper Tiny — Mínimo consumo (menor calidad)</option>
              <option value="base">Whisper Base — Muy ligero</option>
              <option value="small">Whisper Small — Equilibrado (recomendado)</option>
              <option value="medium">Whisper Medium — Mayor calidad, más CPU</option>
            </select>
            <span style={{ fontSize: '0.72rem', color: 'var(--fg-muted)', lineHeight: 1.3 }}>
              Ignorado si hay Groq API Key configurada (usa transcripción cloud automáticamente).
            </span>
          </div>
        </div>

        {/* Macros Section */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <PlayCircle size={16} /> Macros de Comandos ({macros.length})
            </label>
            <button
              onClick={() => setShowAddMacro(!showAddMacro)}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '0.3rem',
                fontSize: '0.75rem',
                padding: '0.25rem 0.5rem',
                backgroundColor: 'rgba(255, 255, 255, 0.08)',
                border: '1px solid var(--border)',
                borderRadius: '4px',
                color: 'var(--fg)',
                cursor: 'pointer',
              }}
            >
              <Plus size={12} /> {showAddMacro ? 'Cancelar' : 'Nuevo'}
            </button>
          </div>

          {/* Add Macro Subform */}
          {showAddMacro && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', padding: '0.75rem', backgroundColor: 'var(--bg)', border: '1px solid var(--border)', borderRadius: '6px' }}>
              <input
                type="text"
                placeholder="Nombre (ej: modo_estudio)"
                value={newMacroName}
                onChange={(e) => setNewMacroName(e.target.value)}
                style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border)', borderRadius: '4px', padding: '0.4rem', color: 'var(--fg)', fontSize: '0.8rem' }}
              />
              <input
                type="text"
                placeholder="Triggers separados por coma (ej: modo estudio, a estudiar)"
                value={newMacroTriggers}
                onChange={(e) => setNewMacroTriggers(e.target.value)}
                style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border)', borderRadius: '4px', padding: '0.4rem', color: 'var(--fg)', fontSize: '0.8rem' }}
              />
              <input
                type="text"
                placeholder="Comandos separados por punto y coma (ej: pon el volumen al 20%; pon música lo-fi)"
                value={newMacroCommands}
                onChange={(e) => setNewMacroCommands(e.target.value)}
                style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border)', borderRadius: '4px', padding: '0.4rem', color: 'var(--fg)', fontSize: '0.8rem' }}
              />
              <button
                onClick={async () => {
                  if (!newMacroName.trim() || !newMacroTriggers.trim() || !newMacroCommands.trim()) return;
                  const trigs = newMacroTriggers.split(',').map((t) => t.trim()).filter(Boolean);
                  const cmds = newMacroCommands.split(';').map((c) => c.trim()).filter(Boolean);
                  const ok = await KokoApiService.saveMacro({
                    name: newMacroName.trim(),
                    triggers: trigs,
                    commands: cmds,
                  });
                  if (ok) {
                    const updated = await KokoApiService.getMacros();
                    setMacros(updated);
                    setNewMacroName('');
                    setNewMacroTriggers('');
                    setNewMacroCommands('');
                    setShowAddMacro(false);
                  }
                }}
                style={{
                  backgroundColor: 'var(--accent-purple, #A855F7)',
                  color: '#fff',
                  border: 'none',
                  borderRadius: '4px',
                  padding: '0.4rem',
                  fontSize: '0.8rem',
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                Guardar Macro
              </button>
            </div>
          )}

          {/* Macro list items */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem', maxHeight: '180px', overflowY: 'auto' }}>
            {macros.map((m) => (
              <div
                key={m.name}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '0.5rem 0.6rem',
                  backgroundColor: 'var(--bg)',
                  border: '1px solid var(--border)',
                  borderRadius: '6px',
                  fontSize: '0.8rem',
                }}
              >
                <div style={{ display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                  <span style={{ fontWeight: 600, color: 'var(--fg)' }}>{m.name}</span>
                  <span style={{ fontSize: '0.7rem', color: 'var(--fg-muted)' }}>
                    [{m.triggers.slice(0, 2).join(', ')}] → {m.commands.length} acciones
                  </span>
                </div>
                <button
                  onClick={async () => {
                    await KokoApiService.deleteMacro(m.name);
                    const updated = await KokoApiService.getMacros();
                    setMacros(updated);
                  }}
                  style={{ background: 'transparent', border: 'none', color: 'var(--fg-muted)', cursor: 'pointer', padding: '2px' }}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </div>
        </div>

      </div>

      <style>{`
        @keyframes slideInRight {
          from { transform: translateX(100%); }
          to { transform: translateX(0); }
        }
      `}</style>
    </div>
  );
};
