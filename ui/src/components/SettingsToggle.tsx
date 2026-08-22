import React from 'react';
import { Settings } from 'lucide-react';

interface SettingsToggleProps {
  onClick: () => void;
  isOpen: boolean;
}

export const SettingsToggle: React.FC<SettingsToggleProps> = ({ onClick, isOpen }) => {
  return (
    <button
      onClick={onClick}
      title="Ajustes"
      style={{
        position: 'fixed',
        top: '1.5rem',
        right: '1.5rem',
        zIndex: 30,
        background: 'transparent',
        border: 'none',
        color: isOpen ? 'var(--fg)' : 'var(--fg-muted)',
        cursor: 'pointer',
        opacity: isOpen ? 1 : 0.4,
        padding: '8px',
        borderRadius: '50%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        transition: 'opacity 0.2s ease, transform 0.2s ease',
      }}
      onMouseEnter={(e) => (e.currentTarget.style.opacity = '1')}
      onMouseLeave={(e) => (e.currentTarget.style.opacity = isOpen ? '1' : '0.4')}
    >
      <Settings size={22} />
    </button>
  );
};
