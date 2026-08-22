import React, { useState, useEffect, useRef } from 'react';
import {
  Folder,
  FolderInput,
  FolderOutput,
  File,
  FileText,
  FileImage,
  FileCode,
  FileArchive,
  ArrowRight,
  Trash2,
  Edit3,
  ExternalLink,
  CheckCircle2,
  Copy,
  Move,
  Sparkles,
  X,
  Globe,
  Youtube,
  Play,
  Rocket,
  Search,
  Cpu,
  Monitor,
  Check
} from 'lucide-react';
import { ActionVisualData, KokoApiService } from '../services/kokoApi';
import './ActionVisualizerPopup.css';

interface ActionVisualizerPopupProps {
  action: ActionVisualData;
  onClose: () => void;
  autoDismissMs?: number; // default 4500ms
  isEmbedded?: boolean;   // if rendered inside the result panel or as floating popup
}

function getItemIcon(itemType?: string, category?: string) {
  if (category === 'youtube') return <Youtube size={17} className="action-item-icon yt-icon" />;
  if (category === 'web') return <Globe size={17} className="action-item-icon web-icon" />;
  if (category === 'app') return <Rocket size={17} className="action-item-icon app-icon" />;

  switch (itemType) {
    case 'image': return <FileImage size={17} className="action-item-icon img-icon" />;
    case 'code': return <FileCode size={17} className="action-item-icon code-icon" />;
    case 'doc': return <FileText size={17} className="action-item-icon doc-icon" />;
    case 'zip': return <FileArchive size={17} className="action-item-icon zip-icon" />;
    default: return <File size={17} className="action-item-icon generic-icon" />;
  }
}

function getSourceIcon(category: string) {
  switch (category) {
    case 'web': return <Search size={22} className="node-icon" />;
    case 'youtube': return <Search size={22} className="node-icon" />;
    case 'app': return <Cpu size={22} className="node-icon" />;
    case 'system': return <Monitor size={22} className="node-icon" />;
    default: return <FolderOutput size={22} className="node-icon" />;
  }
}

function getTargetIcon(category: string, op: string) {
  if (op === 'delete') return <Trash2 size={22} className="node-icon trash-icon" />;
  if (op === 'rename') return <Edit3 size={20} className="node-icon rename-icon" />;

  switch (category) {
    case 'web': return <Globe size={22} className="node-icon web-target-icon" />;
    case 'youtube': return <Play size={22} className="node-icon yt-target-icon" />;
    case 'app': return <Rocket size={22} className="node-icon app-target-icon" />;
    case 'system': return <Check size={22} className="node-icon sys-target-icon" />;
    default: return <FolderInput size={22} className="node-icon" />;
  }
}

export function ActionVisualizerPopup({
  action,
  onClose,
  autoDismissMs = 4500,
  isEmbedded = false,
}: ActionVisualizerPopupProps) {
  const [isPaused, setIsPaused] = useState(false);
  const [actionDone, setActionDone] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const isDelete = action.op === 'delete';
  const isRename = action.op === 'rename';

  // Category Colors
  const colorMap: Record<string, string> = {
    file: isDelete ? '#EF4444' : isRename ? '#38BDF8' : '#84CC16',
    web: '#00F0FF',
    youtube: '#EF4444',
    app: '#A855F7',
    system: '#3B82F6',
  };

  const themeColor = colorMap[action.category] || '#84CC16';

  // Auto-dismiss countdown
  useEffect(() => {
    if (autoDismissMs <= 0 || isPaused) return;

    timerRef.current = setTimeout(() => {
      onClose();
    }, autoDismissMs);

    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [autoDismissMs, isPaused, onClose]);

  const handleActionClick = async () => {
    if (action.actionUrl) {
      window.open(action.actionUrl, '_blank');
      setActionDone(true);
      setTimeout(() => setActionDone(false), 2000);
      return;
    }

    if (action.category === 'file' && action.targetName && !isDelete) {
      try {
        await KokoApiService.processInput(`abre la carpeta ${action.targetName}`);
        setActionDone(true);
        setTimeout(() => setActionDone(false), 2000);
      } catch (err) {
        console.warn('Error opening folder:', err);
      }
    }
  };

  return (
    <div
      className={`action-visualizer-modal ${isEmbedded ? 'is-embedded' : 'is-floating'} cat-${action.category} op-${action.op}`}
      onMouseEnter={() => setIsPaused(true)}
      onMouseLeave={() => setIsPaused(false)}
    >
      {/* CARD HEADER */}
      <div className="action-visual-header">
        <div
          className="action-visual-badge"
          style={{
            backgroundColor: `${themeColor}18`,
            borderColor: `${themeColor}45`,
            color: themeColor,
          }}
        >
          {action.category === 'file' && (isDelete ? <Trash2 size={12} /> : isRename ? <Edit3 size={12} /> : action.op === 'copy' ? <Copy size={12} /> : <Move size={12} />)}
          {action.category === 'web' && <Globe size={12} />}
          {action.category === 'youtube' && <Youtube size={12} />}
          {action.category === 'app' && <Rocket size={12} />}
          {action.category === 'system' && <Cpu size={12} />}
          <span>{action.title}</span>
        </div>

        <div className="action-visual-header-right">
          <span className="action-status-pill">
            <CheckCircle2 size={12} color="#10B981" />
            <span>Completado</span>
          </span>
          <button className="action-close-btn" onClick={onClose} title="Cerrar aviso (Esc)">
            <X size={13} />
          </button>
        </div>
      </div>

      {/* GRAPHIC ANIMATED JOURNEY CONDUIT */}
      <div className="action-journey-stage">
        {/* SOURCE NODE */}
        <div className="action-node source-node">
          <div
            className="action-node-icon-box"
            style={{
              background: `${themeColor}16`,
              borderColor: `${themeColor}35`,
              color: themeColor,
            }}
          >
            {getSourceIcon(action.category)}
          </div>
          <div className="action-node-labels">
            <span className="action-node-sub">{action.sourceSub || 'Origen'}</span>
            <span className="action-node-title" title={action.sourceName || 'Origen'}>
              {action.sourceName || 'Koko'}
            </span>
          </div>
        </div>

        {/* HIGHWAY CONDUIT */}
        <div className="action-conduit">
          <div className="action-conduit-track">
            <div
              className={`action-conduit-stream stream-${action.category} stream-op-${action.op}`}
              style={{
                background: `linear-gradient(90deg, transparent, ${themeColor}, transparent)`,
              }}
            />
          </div>

          {/* FLYING DATA CAPSULE */}
          <div
            className={`action-flying-capsule flying-${action.category} flying-op-${action.op}`}
            style={{
              borderColor: `${themeColor}55`,
            }}
          >
            {getItemIcon(action.itemType, action.category)}
            <div className="action-flying-info">
              <span className="action-flying-name" title={action.itemLabel || ''}>
                {action.itemLabel || 'Acción completada'}
              </span>
              {action.itemSub && (
                <span className="action-flying-sub">{action.itemSub}</span>
              )}
            </div>
            <Sparkles size={11} className="action-sparkle" style={{ color: themeColor }} />
          </div>

          <div className="action-conduit-arrow">
            <ArrowRight size={14} className="action-arrow-pulse" style={{ color: themeColor }} />
          </div>
        </div>

        {/* TARGET NODE */}
        <div className={`action-node target-node ${isDelete ? 'is-trash' : ''}`}>
          <div
            className="action-node-icon-box target-icon-box"
            style={{
              background: isDelete ? 'rgba(239, 68, 68, 0.16)' : `${themeColor}18`,
              borderColor: isDelete ? 'rgba(239, 68, 68, 0.4)' : `${themeColor}40`,
              color: isDelete ? '#EF4444' : themeColor,
            }}
          >
            {getTargetIcon(action.category, action.op)}
          </div>
          <div className="action-node-labels">
            <span className="action-node-sub">
              {isDelete ? 'Destino' : isRename ? 'Nuevo Nombre' : action.targetSub || 'Destino'}
            </span>
            <span className="action-node-title" title={action.targetName || 'Destino'}>
              {action.targetName || 'Completado'}
            </span>
          </div>
        </div>
      </div>

      {/* FOOTER ACTION BUTTON */}
      {(action.actionUrl || (action.category === 'file' && action.targetName && !isDelete)) && (
        <div className="action-visual-footer">
          <button
            className="action-visual-btn"
            onClick={handleActionClick}
            style={{
              color: themeColor,
              borderColor: `${themeColor}40`,
            }}
          >
            <ExternalLink size={12} />
            <span>
              {actionDone
                ? 'Abriendo...'
                : action.actionUrl
                ? `Abrir enlace (${action.targetName || 'Web'})`
                : `Abrir carpeta ${action.targetName}`}
            </span>
          </button>
        </div>
      )}

      {/* AUTO-DISMISS PROGRESS TIMER BAR */}
      {autoDismissMs > 0 && !isEmbedded && (
        <div className="action-countdown-track">
          <div
            className={`action-countdown-fill ${isPaused ? 'is-paused' : ''}`}
            style={{
              animationDuration: `${autoDismissMs}ms`,
              backgroundColor: themeColor,
            }}
          />
        </div>
      )}
    </div>
  );
}
