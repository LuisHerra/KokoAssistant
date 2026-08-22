import { useEffect, useState } from 'react';
import { QuickQueryModal } from './components/QuickQueryModal';
import { FileToastWindow } from './components/FileToastWindow';

export default function App() {
  const [isToastWindow, setIsToastWindow] = useState(false);

  useEffect(() => {
    document.documentElement.classList.add('quick-mode');
    document.body.classList.add('quick-mode');
    document.documentElement.style.backgroundColor = 'transparent';
    document.body.style.backgroundColor = 'transparent';

    // Check if this window instance is the top-right toast window
    const searchParams = new URLSearchParams(window.location.search);
    if (searchParams.get('window') === 'toast' || window.location.hash.includes('toast')) {
      setIsToastWindow(true);
    }
  }, []);

  if (isToastWindow) {
    return <FileToastWindow />;
  }

  return <QuickQueryModal />;
}
