import React, { useState, useRef } from 'react';
import { Keyboard, Mic, Send } from 'lucide-react';

interface InputCapsuleProps {
  onSubmit: (text: string) => void;
  isListening: boolean;
  onToggleVoice: () => void;
}

export const InputCapsule: React.FC<InputCapsuleProps> = ({
  onSubmit,
  isListening,
  onToggleVoice,
}) => {
  const [inputMode, setInputMode] = useState<'voice' | 'keyboard'>('voice');
  const [text, setText] = useState('');
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    onSubmit(text.trim());
    setText('');
    if (inputRef.current) {
      inputRef.current.style.height = 'auto';
    }
  };

  const toggleMode = () => {
    if (inputMode === 'voice') {
      setInputMode('keyboard');
      setTimeout(() => inputRef.current?.focus(), 50);
    } else {
      setInputMode('voice');
      onToggleVoice();
    }
  };

  return (
    <div
      style={{
        position: 'fixed',
        bottom: '2.5rem',
        left: '50%',
        transform: 'translateX(-50%)',
        zIndex: 20,
        width: 'min(90vw, 480px)',
      }}
    >
      <form
        onSubmit={handleSubmit}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '0.75rem',
          backgroundColor: 'var(--bg-elevated)',
          border: '1px solid var(--border)',
          borderRadius: '24px',
          padding: '0.6rem 1.2rem',
          boxShadow: '0 8px 32px rgba(0, 0, 0, 0.4)',
          backdropFilter: 'blur(12px)',
          transition: 'all 0.3s ease',
        }}
      >
        <textarea
          ref={inputRef}
          rows={1}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            e.target.style.height = 'auto';
            e.target.style.height = Math.min(e.target.scrollHeight, 160) + 'px';
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              handleSubmit(e);
            }
          }}
          placeholder={
            inputMode === 'voice'
              ? isListening
                ? 'Escuchando tu voz...'
                : 'Habla o escribe un comando...'
              : 'Escribe un comando para Koko...'
          }
          style={{
            flex: 1,
            background: 'transparent',
            border: 'none',
            outline: 'none',
            color: 'var(--fg)',
            fontSize: '0.95rem',
            letterSpacing: '0.01em',
            resize: 'none',
            minHeight: '22px',
            maxHeight: '160px',
            lineHeight: '1.45',
            padding: '2px 0',
            fontFamily: 'inherit',
          }}
        />

        {text.trim() ? (
          <button
            type="submit"
            style={{
              background: 'var(--accent-purple)',
              border: 'none',
              borderRadius: '50%',
              width: '32px',
              height: '32px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#fff',
              cursor: 'pointer',
              transition: 'transform 0.2s ease',
            }}
          >
            <Send size={16} />
          </button>
        ) : (
          <button
            type="button"
            onClick={toggleMode}
            title={inputMode === 'voice' ? 'Cambiar a modo teclado' : 'Cambiar a modo voz'}
            style={{
              background: 'transparent',
              border: 'none',
              color: inputMode === 'voice' && isListening ? 'var(--accent-cyan)' : 'var(--fg-muted)',
              cursor: 'pointer',
              padding: '4px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              transition: 'color 0.2s ease',
            }}
          >
            {inputMode === 'voice' ? <Mic size={20} /> : <Keyboard size={20} />}
          </button>
        )}
      </form>
    </div>
  );
};
