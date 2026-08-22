import React, { useState, useEffect } from 'react';
import { X, Mic, Cpu, Globe, FolderLock, Volume2, ShieldCheck, MessageSquare } from 'lucide-react';

interface SettingsPanelProps {
  isOpen: boolean;
  onClose: () => void;
}

export const SettingsPanel: React.FC<SettingsPanelProps> = ({ isOpen, onClose }) => {
  const [sttModel, setSttModel] = useState<string>('medium');
  const [language, setLanguage] = useState<string>('es');
  const [verbosity, setVerbosity] = useState<string>('concise');
  const [fsScope, setFsScope] = useState<string>('extended');
  const [wakeword, setWakeword] = useState<boolean>(true);
  const [ttsVoice, setTtsVoice] = useState<string>(() => localStorage.getItem('koko_tts_voice') || 'es-ES-AlvaroNeural');
  const [voiceAuth, setVoiceAuth] = useState<boolean>(false);
  const [availableVoices, setAvailableVoices] = useState<SpeechSynthesisVoice[]>([]);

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
            onChange={(e) => setSttModel(e.target.value)}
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
            <Globe size={16} /> Idioma del Asistente
          </label>
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            style={{
              backgroundColor: 'var(--bg)',
              border: '1px solid var(--border)',
              borderRadius: '6px',
              padding: '0.6rem',
              color: 'var(--fg)',
              outline: 'none',
            }}
          >
            <option value="es">Español (es)</option>
            <option value="auto">Automático (Detección dinámica)</option>
            <option value="en">English (en)</option>
            <option value="fr">Français (fr)</option>
          </select>
        </div>

        {/* Voice Conciseness / Verbosity */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <MessageSquare size={16} /> Estilo de Respuesta por Voz
          </label>
          <select
            value={verbosity}
            onChange={(e) => setVerbosity(e.target.value)}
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
            onChange={(e) => setFsScope(e.target.value)}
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

        {/* File Transfer Visualizer Animation Toggle */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <label style={{ fontSize: '0.85rem', color: 'var(--fg-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <FolderLock size={16} /> Animación Gráfica de Archivos
          </label>
          <input
            type="checkbox"
            checked={localStorage.getItem('koko_show_transfer_visualizer') !== 'false'}
            onChange={(e) => {
              localStorage.setItem('koko_show_transfer_visualizer', e.target.checked.toString());
            }}
            style={{ accentColor: 'var(--accent-lime, #84CC16)', cursor: 'pointer' }}
          />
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
