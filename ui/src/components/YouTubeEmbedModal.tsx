import React, { useState, useEffect } from 'react';
import { Youtube, X, ExternalLink, Play, Sparkles } from 'lucide-react';
import './YouTubeEmbedModal.css';

export interface YouTubeEmbedData {
  videoId: string;
  embedUrl: string;
  title: string;
  channel?: string;
  url: string;
}

interface YouTubeEmbedModalProps {
  data: YouTubeEmbedData;
  onClose: () => void;
  isEmbedded?: boolean;
}

export function YouTubeEmbedModal({ data, onClose, isEmbedded = false }: YouTubeEmbedModalProps) {
  const [isPlaying, setIsPlaying] = useState(true);

  // Close on Escape key
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  const handleOpenExternal = () => {
    if (data.url) {
      window.open(data.url, '_blank');
    }
  };

  return (
    <div className={`yt-embed-root ${isEmbedded ? 'is-embedded' : 'is-floating'}`}>
      {/* HEADER BAR */}
      <div className="yt-embed-header">
        <div className="yt-embed-badge">
          <Youtube size={15} className="yt-badge-icon" />
          <span className="yt-badge-text">YouTube Player</span>
        </div>

        <div className="yt-embed-title-wrap" title={data.title}>
          <span className="yt-embed-title">{data.title}</span>
          {data.channel && <span className="yt-embed-channel">· {data.channel}</span>}
        </div>

        <div className="yt-embed-actions">
          <button
            className="yt-action-btn external-btn"
            onClick={handleOpenExternal}
            title="Abrir en YouTube / Navegador"
          >
            <ExternalLink size={13} />
            <span>Navegador</span>
          </button>
          <button
            className="yt-action-btn close-btn"
            onClick={onClose}
            title="Cerrar reproductor (Esc)"
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {/* VIDEO CONTAINER */}
      <div className="yt-player-container">
        <iframe
          className="yt-iframe"
          src={data.embedUrl || `https://www.youtube-nocookie.com/embed/${data.videoId}?autoplay=1&enablejsapi=1`}
          title={data.title}
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
          allowFullScreen
        />
      </div>

      {/* FOOTER BAR */}
      <div className="yt-embed-footer">
        <div className="yt-footer-left">
          <Sparkles size={12} className="yt-sparkle-icon" />
          <span>Reproduciendo embebido con Koko Assistant</span>
        </div>
        <div className="yt-footer-right">
          <button className="yt-text-link" onClick={handleOpenExternal}>
            Ver en youtube.com →
          </button>
        </div>
      </div>
    </div>
  );
}
