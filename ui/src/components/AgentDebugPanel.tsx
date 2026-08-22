import React from 'react';

export interface DebugStep {
  step?: string;
  language?: string;
  details?: string;
  target_layer?: string;
  complexity?: number;
  intent?: string;
  confidence?: number;
  tool?: string;
  latency_ms?: number;
  parameters?: Record<string, any>;
  [key: string]: any;
}

interface AgentDebugPanelProps {
  isOpen: boolean;
  onClose: () => void;
  steps: DebugStep[];
  latestUserText?: string;
}

export const AgentDebugPanel: React.FC<AgentDebugPanelProps> = ({
  isOpen,
  onClose,
  steps,
  latestUserText,
}) => {
  if (!isOpen) return null;

  return (
    <div
      style={{
        position: 'absolute',
        top: 20,
        left: 20,
        width: 380,
        maxHeight: 'calc(100vh - 120px)',
        backgroundColor: 'rgba(13, 17, 23, 0.85)',
        backdropFilter: 'blur(16px)',
        border: '1px solid rgba(255, 255, 255, 0.12)',
        borderRadius: 16,
        color: '#e6edf3',
        boxShadow: '0 20px 40px rgba(0, 0, 0, 0.5)',
        zIndex: 90,
        display: 'flex',
        flexDirection: 'column',
        fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace',
        overflow: 'hidden',
        transition: 'all 0.3s ease',
      }}
    >
      {/* Header */}
      <div
        style={{
          padding: '14px 18px',
          borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          background: 'rgba(22, 27, 34, 0.6)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: 16 }}>⚡</span>
          <span style={{ fontWeight: 600, fontSize: 14, letterSpacing: '0.5px' }}>
            AGENT DEBUG INSPECTOR (PANE 2)
          </span>
        </div>
        <button
          onClick={onClose}
          style={{
            background: 'none',
            border: 'none',
            color: '#8b949e',
            cursor: 'pointer',
            fontSize: 18,
            lineHeight: 1,
          }}
        >
          ✕
        </button>
      </div>

      {/* Content */}
      <div
        style={{
          padding: 16,
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 12,
        }}
      >
        {latestUserText && (
          <div
            style={{
              fontSize: 12,
              color: '#8b949e',
              background: 'rgba(255, 255, 255, 0.04)',
              padding: '8px 12px',
              borderRadius: 8,
              borderLeft: '3px solid #58a6ff',
            }}
          >
            <strong>User:</strong> "{latestUserText}"
          </div>
        )}

        {steps.length === 0 ? (
          <div
            style={{
              padding: '24px 0',
              textAlign: 'center',
              color: '#8b949e',
              fontSize: 13,
            }}
          >
            Esperando consultas para mostrar la traza de ejecución del agente...
          </div>
        ) : (
          steps.map((step, idx) => {
            const stepType = step.step || 'info';

            return (
              <div
                key={idx}
                style={{
                  background: 'rgba(255, 255, 255, 0.03)',
                  border: '1px solid rgba(255, 255, 255, 0.06)',
                  borderRadius: 10,
                  padding: 12,
                  fontSize: 12,
                }}
              >
                {stepType === 'language_detection' && (
                  <div>
                    <span style={{ color: '#79c0ff', fontWeight: 600 }}>🌐 Idioma Detectado:</span>{' '}
                    <code style={{ color: '#d2a8ff' }}>{step.language}</code>
                  </div>
                )}

                {stepType === 'system_inspection' && (
                  <div>
                    <div style={{ color: '#e3b341', fontWeight: 600, marginBottom: 4 }}>
                      🔍 Inspección de Archivos / Sistema:
                    </div>
                    <pre
                      style={{
                        margin: 0,
                        whiteSpace: 'pre-wrap',
                        wordBreak: 'break-word',
                        fontSize: 11,
                        color: '#8b949e',
                        background: 'rgba(0, 0, 0, 0.3)',
                        padding: 8,
                        borderRadius: 6,
                        maxHeight: 140,
                        overflowY: 'auto',
                      }}
                    >
                      {step.details}
                    </pre>
                  </div>
                )}

                {stepType === 'ai_routing' && (
                  <div>
                    <span style={{ color: '#ffa657', fontWeight: 600 }}>🧠 Enrutado AI:</span>{' '}
                    Capa <code style={{ color: '#7ee787' }}>{step.target_layer}</code> (Complejidad:{' '}
                    {step.complexity})
                  </div>
                )}

                {stepType === 'intent_parsed' && (
                  <div>
                    <span style={{ color: '#7ee787', fontWeight: 600 }}>⚡ Intent NLU:</span>{' '}
                    <code style={{ color: '#58a6ff' }}>{step.intent}</code>{' '}
                    <span style={{ color: '#8b949e' }}>(Conf: {step.confidence})</span>
                  </div>
                )}

                {stepType === 'tool_executed' && (
                  <div>
                    <span style={{ color: '#f0883e', fontWeight: 600 }}>🛠️ Herramienta:</span>{' '}
                    <code>{step.tool}</code> ({step.latency_ms} ms)
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
