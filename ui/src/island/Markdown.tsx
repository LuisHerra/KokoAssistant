/**
 * Lightweight, safe Markdown renderer for Koko's answers (no innerHTML).
 * Supports: paragraphs, # headings, - / 1. lists, ``` code blocks, `inline code`,
 * **bold**, *italic*, ~~strikethrough~~, [links](url) and bare URLs.
 */
import { Fragment, type ReactNode } from 'react';

function openExternal(url: string) {
  if ('__TAURI_INTERNALS__' in window) {
    import('../services/kokoApi').then(({ KokoApiService }) => KokoApiService.openUrl(url));
  } else window.open(url, '_blank', 'noopener');
}

const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(~~[^~]+~~)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(\[[^\]]+\]\([^)\s]+\))|(https?:\/\/[^\s)]+)/g;

function inline(text: string, key = 'i'): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  INLINE.lastIndex = 0;
  let n = 0;
  while ((m = INLINE.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    const k = `${key}-${n++}`;
    if (m[1]) out.push(<code key={k} className="md-code">{t.slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={k}>{inline(t.slice(2, -2), k)}</strong>);
    else if (m[3]) out.push(<s key={k}>{inline(t.slice(2, -2), k)}</s>);
    else if (m[4]) out.push(<em key={k}>{inline(t.slice(1, -1), k)}</em>);
    else if (m[5]) {
      const [, label, url] = /\[([^\]]+)\]\(([^)]+)\)/.exec(t)!;
      out.push(<a key={k} href={url} onClick={(e) => { e.preventDefault(); openExternal(url); }}>{label}</a>);
    } else if (m[6]) {
      out.push(<a key={k} href={t} onClick={(e) => { e.preventDefault(); openExternal(t); }}>{t.replace(/^https?:\/\//, '').slice(0, 40)}</a>);
    }
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r/g, '').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  let k = 0;
  while (i < lines.length) {
    const line = lines[i];
    // code block
    if (line.trim().startsWith('```')) {
      const lang = line.trim().slice(3).trim();
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith('```')) code.push(lines[i++]);
      i++;
      blocks.push(
        <pre key={k++} className="md-pre" data-lang={lang || undefined}>
          <code>{code.join('\n')}</code>
        </pre>,
      );
      continue;
    }
    // headings
    const h = /^(#{1,3})\s+(.*)$/.exec(line);
    if (h) {
      blocks.push(<div key={k++} className={`md-h md-h${h[1].length}`}>{inline(h[2], `h${k}`)}</div>);
      i++;
      continue;
    }
    // lists
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]/.test(line);
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*([-*•]|\d+[.)])\s+/, ''));
        i++;
      }
      const L = ordered ? 'ol' : 'ul';
      blocks.push(<L key={k++} className="md-list">{items.map((it, j) => <li key={j}>{inline(it, `l${k}-${j}`)}</li>)}</L>);
      continue;
    }
    // blank
    if (!line.trim()) { i++; continue; }
    // paragraph (joins consecutive lines)
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,3}\s|```|\s*([-*•]|\d+[.)])\s)/.test(lines[i])) para.push(lines[i++]);
    blocks.push(<p key={k++} className="md-p">{para.map((p, j) => <Fragment key={j}>{j > 0 && <br />}{inline(p, `p${k}-${j}`)}</Fragment>)}</p>);
  }
  return <div className="md">{blocks}</div>;
}
