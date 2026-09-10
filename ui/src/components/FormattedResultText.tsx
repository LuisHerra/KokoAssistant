import React from 'react';
import { ExternalLink } from 'lucide-react';
import { KokoAPI } from '../services/kokoApi';

interface FormattedResultTextProps {
  text: string;
  className?: string;
}

export async function openExternalUrl(rawUrl: string) {
  let url = rawUrl.trim();
  if (url.startsWith('www.')) {
    url = 'https://' + url;
  }
  // 1. Open natively via Koko IPC server in default system browser
  try {
    const ok = await KokoAPI.openUrl(url);
    if (ok) return;
  } catch (err) {
    console.warn('[FormattedResultText] Backend openUrl failed, falling back to window.open:', err);
  }

  // 2. Fallback for browser/web environments
  try {
    window.open(url, '_blank', 'noopener,noreferrer');
  } catch (err) {
    console.warn('[FormattedResultText] Failed to open URL:', err);
  }
}


/**
 * Renders response text with clickable links (Markdown [text](url) and raw URLs),
 * bold formatting, inline code, and full text-selection support.
 */
export const FormattedResultText: React.FC<FormattedResultTextProps> = ({ text, className }) => {
  if (!text) return null;

  // Split by Markdown links or raw URLs
  // Pattern 1: [Link text](https://...)
  // Pattern 2: https?://... or www....
  const linkRegex = /(\[[^\]]+\]\([^\)]+\)|https?:\/\/[^\s<>"'\)]+|www\.[^\s<>"'\)]+)/gi;
  const parts = text.split(linkRegex);

  const renderFormattedChunk = (chunk: string, keyPrefix: string) => {
    // Split by newlines to preserve paragraphs
    const lines = chunk.split('\n');
    return lines.map((line, lineIdx) => {
      // Parse **bold** and `code` inside line
      const subRegex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
      const subParts = line.split(subRegex);

      const parsedLine = subParts.map((subPart, subIdx) => {
        if (subPart.startsWith('**') && subPart.endsWith('**') && subPart.length > 4) {
          return (
            <strong key={`${keyPrefix}-${lineIdx}-${subIdx}`} style={{ fontWeight: 700 }}>
              {subPart.slice(2, -2)}
            </strong>
          );
        }
        if (subPart.startsWith('`') && subPart.endsWith('`') && subPart.length > 2) {
          return (
            <code
              key={`${keyPrefix}-${lineIdx}-${subIdx}`}
              style={{
                fontFamily: 'monospace',
                fontSize: '0.9em',
                background: 'rgba(0, 0, 0, 0.08)',
                padding: '2px 5px',
                borderRadius: '4px',
                userSelect: 'text',
              }}
            >
              {subPart.slice(1, -1)}
            </code>
          );
        }
        return <React.Fragment key={`${keyPrefix}-${lineIdx}-${subIdx}`}>{subPart}</React.Fragment>;
      });

      return (
        <React.Fragment key={`${keyPrefix}-${lineIdx}`}>
          {parsedLine}
          {lineIdx < lines.length - 1 && <br />}
        </React.Fragment>
      );
    });
  };

  return (
    <div className={className} style={{ userSelect: 'text', WebkitUserSelect: 'text', cursor: 'text' }}>
      {parts.map((part, idx) => {
        if (!part) return null;

        // Check for Markdown link [Label](url)
        const mdLinkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
        if (mdLinkMatch) {
          const label = mdLinkMatch[1];
          const url = mdLinkMatch[2];
          return (
            <a
              key={idx}
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="quick-dock-result-link"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                openExternalUrl(url);
              }}
              title={`Abrir ${url}`}
            >
              <span>{label}</span>
              <ExternalLink size={12} className="link-icon" />
            </a>
          );
        }

        // Check for plain URL
        if (/^(https?:\/\/|www\.)/i.test(part)) {
          const directUrl = part.startsWith('www.') ? `https://${part}` : part;
          return (
            <a
              key={idx}
              href={directUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="quick-dock-result-link"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                openExternalUrl(directUrl);
              }}
              title={`Abrir ${part}`}
            >
              <span>{part}</span>
              <ExternalLink size={12} className="link-icon" />
            </a>
          );
        }


        return <React.Fragment key={idx}>{renderFormattedChunk(part, `part-${idx}`)}</React.Fragment>;
      })}
    </div>
  );
};
