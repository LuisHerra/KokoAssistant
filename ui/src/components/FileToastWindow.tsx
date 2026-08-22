import React, { useState, useEffect } from 'react';
import { FileTransferData } from '../services/kokoApi';
import { FileTransferVisualizer } from './FileTransferVisualizer';
import './FileToastWindow.css';

export function FileToastWindow() {
  const [transfer, setTransfer] = useState<FileTransferData | null>(null);
  const [isPaused, setIsPaused] = useState(false);

  useEffect(() => {
    // 1. Tauri Event Listener
    let unlistenTauri: (() => void) | null = null;
    const setupTauri = async () => {
      try {
        const { listen } = await import('@tauri-apps/api/event');
        const { getCurrentWebviewWindow } = await import('@tauri-apps/api/webviewWindow');
        const currentWin = getCurrentWebviewWindow();

        unlistenTauri = await listen<FileTransferData>('show-file-transfer-toast', async (event) => {
          if (event.payload) {
            setTransfer(event.payload);
            await currentWin.show();
            await currentWin.setAlwaysOnTop(true);
          }
        });
      } catch (e) {
        console.warn('Tauri event listener not available:', e);
      }
    };
    setupTauri();

    // 2. BroadcastChannel fallback (works across all tabs/windows in Vite & browser)
    let channel: BroadcastChannel | null = null;
    try {
      channel = new BroadcastChannel('koko_toast_channel');
      channel.onmessage = async (e) => {
        if (e.data && e.data.type === 'SHOW_FILE_TRANSFER') {
          setTransfer(e.data.transfer);
          try {
            const { getCurrentWebviewWindow } = await import('@tauri-apps/api/webviewWindow');
            const currentWin = getCurrentWebviewWindow();
            await currentWin.show();
            await currentWin.setAlwaysOnTop(true);
          } catch {
            // Browser dev mode fallback
          }
        }
      };
    } catch (e) {
      console.warn('BroadcastChannel error:', e);
    }

    return () => {
      if (unlistenTauri) unlistenTauri();
      if (channel) channel.close();
    };
  }, []);

  const handleClose = async () => {
    setTransfer(null);
    try {
      const { getCurrentWebviewWindow } = await import('@tauri-apps/api/webviewWindow');
      const currentWin = getCurrentWebviewWindow();
      await currentWin.hide();
    } catch {
      // Browser fallback
    }
  };

  // Auto-dismiss countdown (4.5s)
  useEffect(() => {
    if (!transfer || isPaused) return;

    const timer = setTimeout(() => {
      handleClose();
    }, 4500);

    return () => clearTimeout(timer);
  }, [transfer, isPaused]);

  if (!transfer) {
    return <div className="toast-empty-container" />;
  }

  return (
    <div
      className="toast-window-root"
      onMouseEnter={() => setIsPaused(true)}
      onMouseLeave={() => setIsPaused(false)}
    >
      <FileTransferVisualizer transfer={transfer} onClose={handleClose} />
      <div className="toast-countdown-track">
        <div className={`toast-countdown-fill ${isPaused ? 'is-paused' : ''}`} />
      </div>
    </div>
  );
}
