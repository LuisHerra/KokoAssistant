import IslandApp from './island/IslandApp';

/** Koko lives entirely in the Dynamic Island (the classic window was removed). */
export default function App() {
  document.documentElement.classList.add('island-mode');
  return <IslandApp />;
}
