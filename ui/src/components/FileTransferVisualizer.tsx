import React, { useState } from 'react';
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
  X
} from 'lucide-react';
import { FileTransferData, KokoApiService } from '../services/kokoApi';
import './FileTransferVisualizer.css';

interface FileTransferVisualizerProps {
  transfer: FileTransferData;
  onClose?: () => void;
}

function getFileIcon(fileName: string, isDir?: boolean) {
  if (isDir) return <Folder size={18} className="file-type-icon dir-icon" />;
  const ext = fileName.split('.').pop()?.toLowerCase() || '';
  if (['png', 'jpg', 'jpeg', 'gif', 'svg', 'webp', 'bmp'].includes(ext)) {
    return <FileImage size={18} className="file-type-icon img-icon" />;
  }
  if (['py', 'js', 'ts', 'tsx', 'jsx', 'json', 'html', 'css', 'rs', 'cpp', 'c', 'java'].includes(ext)) {
    return <FileCode size={18} className="file-type-icon code-icon" />;
  }
  if (['zip', 'rar', '7z', 'tar', 'gz'].includes(ext)) {
    return <FileArchive size={18} className="file-type-icon zip-icon" />;
  }
  if (['pdf', 'docx', 'doc', 'txt', 'md', 'xlsx', 'pptx'].includes(ext)) {
    return <FileText size={18} className="file-type-icon doc-icon" />;
  }
  return <File size={18} className="file-type-icon generic-icon" />;
}

function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function FileTransferVisualizer({ transfer, onClose }: FileTransferVisualizerProps) {
  const [isOpenFolderSuccess, setIsOpenFolderSuccess] = useState(false);

  const isDelete = transfer.op === 'delete';
  const isRename = transfer.op === 'rename';
  const isCopy = transfer.op === 'copy';
  const isMove = transfer.op === 'move';

  const opLabel = isDelete
    ? 'Eliminación'
    : isRename
    ? 'Renombrado'
    : isCopy
    ? 'Copia de archivo'
    : 'Movimiento de archivo';

  const opColor = isDelete ? '#EF4444' : isRename ? '#38BDF8' : isCopy ? '#10B981' : '#84CC16';

  const handleOpenDestination = async () => {
    if (transfer.destPath && !isDelete) {
      try {
        await KokoApiService.processInput(`abre la carpeta ${transfer.destFolder || transfer.destPath}`);
        setIsOpenFolderSuccess(true);
        setTimeout(() => setIsOpenFolderSuccess(false), 2500);
      } catch (err) {
        console.warn('Error opening destination:', err);
      }
    }
  };

  return (
    <div className={`transfer-visualizer-card op-${transfer.op}`}>
      {/* HEADER WITH BADGE */}
      <div className="transfer-header">
        <div className="transfer-badge" style={{ backgroundColor: `${opColor}22`, borderColor: `${opColor}55`, color: opColor }}>
          {isDelete && <Trash2 size={12} />}
          {isRename && <Edit3 size={12} />}
          {isCopy && <Copy size={12} />}
          {isMove && <Move size={12} />}
          <span>{opLabel}</span>
        </div>

        <div className="transfer-header-right">
          <span className="transfer-status-pill">
            <CheckCircle2 size={12} color="#10B981" />
            <span>Completado</span>
          </span>
          {onClose && (
            <button className="transfer-close-btn" onClick={onClose} title="Cerrar visor">
              <X size={13} />
            </button>
          )}
        </div>
      </div>

      {/* GRAPHIC ANIMATED JOURNEY TRACK */}
      <div className="transfer-journey-stage">
        {/* SOURCE NODE */}
        <div className="journey-node source-node">
          <div className="node-icon-box">
            <FolderOutput size={22} className="node-icon" />
          </div>
          <div className="node-label-col">
            <span className="node-sub">Origen</span>
            <span className="node-title" title={transfer.sourcePath}>
              {transfer.sourceFolder || 'Origen'}
            </span>
          </div>
        </div>

        {/* ANIMATED CONDUIT HIGHWAY */}
        <div className="journey-conduit">
          <div className="conduit-track">
            <div className={`conduit-stream stream-${transfer.op}`} />
          </div>

          {/* FLYING FILE CAPSULE */}
          <div className={`flying-file-capsule flying-${transfer.op}`}>
            {getFileIcon(transfer.fileName, transfer.isDir)}
            <div className="flying-file-info">
              <span className="flying-name" title={transfer.fileName}>
                {transfer.fileName}
              </span>
              {transfer.sizeBytes && (
                <span className="flying-size">{formatBytes(transfer.sizeBytes)}</span>
              )}
            </div>
            <Sparkles size={11} className="sparkle-tail" />
          </div>

          <div className="conduit-arrow-indicator">
            <ArrowRight size={14} className="arrow-pulse" />
          </div>
        </div>

        {/* DESTINATION NODE */}
        <div className={`journey-node dest-node ${isDelete ? 'is-trash' : ''}`}>
          <div className="node-icon-box dest-icon-box">
            {isDelete ? (
              <Trash2 size={22} className="node-icon trash-icon" />
            ) : isRename ? (
              <Edit3 size={20} className="node-icon rename-icon" />
            ) : (
              <FolderInput size={22} className="node-icon" />
            )}
          </div>
          <div className="node-label-col">
            <span className="node-sub">
              {isDelete ? 'Destino' : isRename ? 'Nuevo Nombre' : 'Destino'}
            </span>
            <span className="node-title" title={transfer.destPath}>
              {isRename ? (transfer.newFileName || transfer.destFolder) : (transfer.destFolder || 'Destino')}
            </span>
          </div>
        </div>
      </div>

      {/* FOOTER ACTIONS */}
      {!isDelete && transfer.destFolder && (
        <div className="transfer-footer">
          <button
            className="transfer-action-btn"
            onClick={handleOpenDestination}
            title="Abrir carpeta de destino en el Explorador"
          >
            <ExternalLink size={12} />
            <span>{isOpenFolderSuccess ? 'Abriendo carpeta...' : `Abrir carpeta ${transfer.destFolder}`}</span>
          </button>
        </div>
      )}
    </div>
  );
}
