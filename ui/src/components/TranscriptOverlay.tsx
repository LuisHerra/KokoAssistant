import React from 'react';

interface TranscriptOverlayProps {
  text: string;
  visible: boolean;
}

export const TranscriptOverlay: React.FC<TranscriptOverlayProps> = ({ text, visible }) => {
  if (!text) return null;

  return (
    <div
      style={{
        position: 'fixed',
        bottom: '6.5rem',
        left: '50%',
        transform: 'translateX(-50%)',
        zIndex: 15,
        width: 'min(85vw, 600px)',
        textAlign: 'center',
        opacity: visible ? 1 : 0,
        transition: 'opacity 0.5s ease-in-out',
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          display: 'inline-block',
          fontFamily: 'var(--font-hud)',
          fontSize: '0.85rem',
          color: 'var(--fg-muted)',
          lineHeight: 1.5,
          letterSpacing: '0.03em',
          backgroundColor: 'rgba(10, 10, 12, 0.75)',
          padding: '0.5rem 1rem',
          borderRadius: '8px',
          backdropFilter: 'blur(8px)',
          border: '1px solid rgba(255, 255, 255, 0.05)',
        }}
      >
        {text}
      </div>
    </div>
  );
};
