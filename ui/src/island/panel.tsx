/**
 * Full panel inside the island (replaces the classic window).
 * Tabs: History · Sessions · Settings (General, Voice, AI, Profiles, Macros) · Plugins.
 */
import { useCallback, useEffect, useState } from 'react';
import {
  EDGE_TTS_VOICES,
  KokoApiService,
  type ExtensionItem,
  type MacroData,
  type SessionItem,
  type UserProfile,
} from '../services/kokoApi';
import ElasticSlider from '../components/reactbits/ElasticSlider';
import { prefs, setPref, speak, useHistory, type Prefs } from './runtime';
import { SCENES } from './auroraPalette';

export type PanelTab = 'history' | 'sessions' | 'settings' | 'plugins';
type SettingsSection = 'general' | 'voice' | 'ai' | 'profiles' | 'macros';

const LANGS: Array<[string, string]> = [
  ['auto', 'Automático'], ['es', 'Español'], ['en', 'English'], ['fr', 'Français'], ['de', 'Deutsch'],
  ['it', 'Italiano'], ['pt', 'Português'], ['ca', 'Català'], ['gl', 'Galego'], ['eu', 'Euskara'],
];

const RATES = [0.75, 0.9, 1, 1.15, 1.3, 1.5];
const nearestRate = (r: number) => RATES.reduce((a, b) => (Math.abs(b - r) < Math.abs(a - r) ? b : a), 1);
/** Short sample so you can hear the speed you picked. */
let sampleT = 0;
function speakSample() {
  window.clearTimeout(sampleT);
  sampleT = window.setTimeout(() => speak('Así sueno a esta velocidad.'), 250);
}

// ---------------------------------------------------------------- primitives
function Row({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="pn-row">
      <div className="pn-row-l">
        <div>{label}</div>
        {hint && <div className="pn-hint">{hint}</div>}
      </div>
      <div className="pn-row-r">{children}</div>
    </div>
  );
}
function Switch({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return <button className="pn-switch" role="switch" aria-checked={on} aria-label={label} data-on={on || undefined} onClick={() => onChange(!on)} />;
}
function Select({ value, options, onChange, label }: { value: string; options: Array<[string, string]>; onChange: (v: string) => void; label: string }) {
  return (
    <select className="pn-select" value={value} aria-label={label} onChange={(e) => onChange(e.target.value)}>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
}
function Seg<T extends string>({ value, options, onChange, label }: { value: T; options: Array<[T, string]>; onChange: (v: T) => void; label: string }) {
  return (
    <div className="iv-seg" role="radiogroup" aria-label={label}>
      {options.map(([v, l]) => (
        <button key={v} role="radio" aria-checked={value === v} data-on={value === v || undefined} onClick={() => onChange(v)}>{l}</button>
      ))}
    </div>
  );
}
function Toast({ msg }: { msg: string | null }) {
  return msg ? <div className="pn-toast" role="status">{msg}</div> : null;
}
function useToast() {
  const [msg, setMsg] = useState<string | null>(null);
  const show = useCallback((m: string) => {
    setMsg(m);
    window.setTimeout(() => setMsg(null), 2200);
  }, []);
  return [msg, show] as const;
}

// ---------------------------------------------------------------- panel
export function PanelView({
  tab,
  onTab,
  onRun,
  onClose,
}: {
  tab: PanelTab;
  onTab: (t: PanelTab) => void;
  onRun: (text: string) => void;
  onClose: () => void;
}) {
  return (
    <div className="pn">
      <div className="pn-tabs" role="tablist">
        {([['history', 'Historial'], ['sessions', 'Sesiones'], ['settings', 'Ajustes'], ['plugins', 'Plugins']] as const).map(([t, l]) => (
          <button key={t} role="tab" aria-selected={tab === t} data-on={tab === t || undefined} onClick={() => onTab(t)}>{l}</button>
        ))}
        <button className="pn-close" onClick={onClose} aria-label="Cerrar panel">✕</button>
      </div>
      <div className="pn-body">
        {tab === 'history' && <HistoryTab onRun={onRun} />}
        {tab === 'sessions' && <SessionsTab />}
        {tab === 'settings' && <SettingsTab />}
        {tab === 'plugins' && <PluginsTab />}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- history
function HistoryTab({ onRun }: { onRun: (t: string) => void }) {
  const [items, clear] = useHistory();
  if (!items.length) return <div className="pn-empty">Aún no has pedido nada. Pulsa Ctrl+Shift+K para empezar.</div>;
  return (
    <>
      <div className="pn-list">
        {items.map((h, i) => (
          <button key={i} className="pn-item" onClick={() => onRun(h.query)}>
            <div className="pn-item-t">{h.query}</div>
            {h.result && <div className="pn-hint pn-clamp">{h.result}</div>}
          </button>
        ))}
      </div>
      <button className="pn-link" onClick={clear}>Borrar historial</button>
    </>
  );
}

// ---------------------------------------------------------------- sessions
function SessionsTab() {
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [active, setActive] = useState<string | undefined>();
  const load = useCallback(async () => {
    const r = await KokoApiService.getSessions();
    setSessions(r.sessions);
    setActive(r.activeSessionId);
  }, []);
  useEffect(() => { load(); }, [load]);
  return (
    <>
      <button className="iv-btn pn-mb" onClick={async () => { await KokoApiService.createSession(); load(); }}>Nueva conversación</button>
      <div className="pn-list">
        {sessions.map((s) => (
          <div key={s.id} className="pn-item pn-item-row" data-on={s.id === active || undefined}>
            <button className="pn-grow" onClick={async () => { await KokoApiService.restoreSession(s.id); load(); }}>
              <div className="pn-item-t">{s.title}</div>
              <div className="pn-hint">{s.date_str} · {s.turn_count} turnos</div>
            </button>
            <button className="pn-x" aria-label={`Borrar ${s.title}`} onClick={async () => { await KokoApiService.deleteSession(s.id); load(); }}>✕</button>
          </div>
        ))}
        {!sessions.length && <div className="pn-empty">No hay conversaciones guardadas.</div>}
      </div>
    </>
  );
}

// ---------------------------------------------------------------- settings
function SettingsTab() {
  const [sec, setSec] = useState<SettingsSection>('general');
  return (
    <div className="pn-settings">
      <nav className="pn-side">
        {([['general', 'General'], ['voice', 'Voz'], ['ai', 'IA'], ['profiles', 'Perfiles'], ['macros', 'Macros']] as const).map(([k, l]) => (
          <button key={k} data-on={sec === k || undefined} onClick={() => setSec(k)}>{l}</button>
        ))}
      </nav>
      <div className="pn-sec">
        {sec === 'general' && <GeneralSec />}
        {sec === 'voice' && <VoiceSec />}
        {sec === 'ai' && <AiSec />}
        {sec === 'profiles' && <ProfilesSec />}
        {sec === 'macros' && <MacrosSec />}
      </div>
    </div>
  );
}

function usePrefs(): [Prefs, <K extends keyof Prefs>(k: K, v: Prefs[K]) => void] {
  const [p, setP] = useState(prefs());
  return [p, (k, v) => { setPref(k, v); setP(prefs()); }];
}

function GeneralSec() {
  const [p, set] = usePrefs();
  const [lang, setLang] = useState(p.sttLanguage);
  const [scope, setScope] = useState<'restricted' | 'extended'>('restricted');
  useEffect(() => {
    KokoApiService.getStatus().then((s) => {
      if (s.language) setLang(s.language);
      if (s.fs_scope === 'extended' || s.fs_scope === 'restricted') setScope(s.fs_scope);
    });
  }, []);
  return (
    <>
      <Row label="Tu nombre">
        <input className="pn-input" value={p.userName} onChange={(e) => set('userName', e.target.value)} placeholder="Luis" aria-label="Tu nombre" />
      </Row>
      <Row label="Idioma" hint="De la voz y de las respuestas">
        <Select label="Idioma" value={lang} options={LANGS} onChange={(v) => { setLang(v); set('sttLanguage', v); KokoApiService.updateAssistantConfig({ language: v }); }} />
      </Row>
      <Row label="Acceso a archivos" hint="Restringido: solo tus carpetas personales">
        <Seg label="Acceso a archivos" value={scope} options={[['restricted', 'Restringido'], ['extended', 'Todo el disco']]}
          onChange={(v) => { setScope(v); KokoApiService.updateAssistantConfig({ fs_scope: v }); }} />
      </Row>
      <Row label="Isla siempre visible" hint="Si está apagado, Koko solo aparece con Ctrl+Shift+K o al llamarle">
        <Switch label="Isla siempre visible" on={p.alwaysVisible} onChange={(v) => set('alwaysVisible', v)} />
      </Row>
      <Row label="Reproductor siempre visible" hint="Si está apagado, el reproductor aparece al pasar el ratón por la isla mini">
        <Switch label="Reproductor siempre visible" on={p.showMusic} onChange={(v) => set('showMusic', v)} />
      </Row>
      <Row label="Color de la aurora" hint={p.auroraMode === 'auto' ? 'Cambia sola; azul y verde son los más habituales' : undefined}>
        <Select label="Color de la aurora" value={p.auroraMode}
          options={[['auto', 'Automático'], ...SCENES.map((s) => [s.name, s.label] as [string, string]), ['custom', 'Personalizado']]}
          onChange={(v) => set('auroraMode', v)} />
        {p.auroraMode === 'custom' && (
          <input type="color" className="pn-color" value={p.auroraCustom} aria-label="Color personalizado"
            onChange={(e) => set('auroraCustom', e.target.value)} />
        )}
      </Row>
      <div className="pn-swatches">
        {SCENES.map((s) => (
          <button key={s.name} className="pn-swatch" data-on={p.auroraMode === s.name || undefined} title={s.label} aria-label={`Aurora ${s.label}`}
            style={{ background: `linear-gradient(135deg, ${s.stops.join(', ')})` }} onClick={() => set('auroraMode', s.name)} />
        ))}
      </div>
      <Row label="Atajos" hint="Fijos por ahora">
        <span className="pn-hint">Ctrl+Shift+K escribir · Ctrl+Shift+X callar</span>
      </Row>
      <Row label="Salir de Koko">
        <button className="iv-btn iv-btn-danger" onClick={exitApp}>Cerrar Koko</button>
      </Row>
    </>
  );
}

function VoiceSec() {
  const [p, set] = usePrefs();
  const [wakeMode, setWakeMode] = useState(false);
  const [words, setWords] = useState<string[]>([]);
  const [newWord, setNewWord] = useState('');
  const [toast, show] = useToast();
  useEffect(() => {
    KokoApiService.getWakewords().then(setWords);
    KokoApiService.getStatus().then((s) => setWakeMode(!!s.wakeword_mode));
  }, []);
  const saveWords = (w: string[]) => { setWords(w); KokoApiService.setWakewords(w); };
  return (
    <>
      <Toast msg={toast} />
      <Row label="Silenciar a Koko"><Switch label="Silenciar" on={p.ttsMuted} onChange={(v) => { set('ttsMuted', v); if (v) KokoApiService.stopAudio(); }} /></Row>
      <Row label="Voz" hint="ElevenLabs se activa en Plugins">
        <Select label="Voz" value={p.ttsVoice} options={EDGE_TTS_VOICES.map((v) => [v, v.replace('Neural', '')])} onChange={(v) => set('ttsVoice', v)} />
      </Row>
      <Row label="Velocidad de la voz">
        <Seg label="Velocidad de la voz" value={String(nearestRate(p.ttsRate))}
          options={RATES.map((r) => [String(r), `${r}×`] as [string, string])}
          onChange={(v) => { set('ttsRate', Number(v)); speakSample(); }} />
      </Row>
      <Row label="Respuestas">
        <Seg label="Longitud" value={p.verbosity} options={[['concise', 'Cortas'], ['normal', 'Normales'], ['detailed', 'Detalladas']]} onChange={(v) => set('verbosity', v)} />
      </Row>
      <Row label="Escucha con palabra clave" hint="Koko espera a que le llames">
        <Switch label="Palabra clave" on={wakeMode} onChange={async (v) => setWakeMode((await KokoApiService.toggleWakewordMode(v)).wakeword_mode)} />
      </Row>
      <div className="pn-chips">
        {words.map((w) => (
          <span key={w} className="pn-chip">{w}<button aria-label={`Quitar ${w}`} onClick={() => saveWords(words.filter((x) => x !== w))}>✕</button></span>
        ))}
        <form onSubmit={(e) => { e.preventDefault(); const w = newWord.trim().toLowerCase(); if (w && !words.includes(w)) saveWords([...words, w]); setNewWord(''); }}>
          <input className="pn-input pn-input-sm" value={newWord} onChange={(e) => setNewWord(e.target.value)} placeholder="Añadir palabra" aria-label="Añadir palabra clave" />
        </form>
      </div>
      <Row label="Calibrar micrófono" hint="Mide el ruido de tu habitación">
        <button className="iv-btn" onClick={async () => { const r = await KokoApiService.calibrateMic(); show(r.success ? `Umbral: ${r.threshold?.toFixed(3)}` : r.message || 'No se pudo calibrar'); }}>Calibrar</button>
      </Row>
      <Row label="Permisos del micrófono" hint="Si Windows lo bloqueó">
        <button className="iv-btn" onClick={async () => show((await KokoApiService.resetMicPermissions()) ? 'Reinicia Koko para volver a pedirlo' : 'No había nada que restablecer')}>Restablecer</button>
      </Row>
    </>
  );
}

function AiSec() {
  const [ultra, setUltra] = useState(false);
  const [autoUltra, setAutoUltra] = useState(true);
  const [gaming, setGaming] = useState(false);
  const [gamingStt, setGamingStt] = useState('small');
  const [memory, setMemory] = useState('');
  const [toast, show] = useToast();
  useEffect(() => {
    KokoApiService.getStatus().then((s) => {
      setUltra(!!s.ultra_mode); setAutoUltra(s.auto_ultra ?? true); setGaming(!!s.gaming_mode);
      if (s.stt_model_gaming) setGamingStt(s.stt_model_gaming);
    });
    KokoApiService.getCoreMemory().then(setMemory);
  }, []);
  return (
    <>
      <Toast msg={toast} />
      <Row label="Modo Ultra" hint="Usa siempre el modelo de IA para entenderte">
        <Switch label="Ultra" on={ultra} onChange={async (v) => setUltra((await KokoApiService.toggleUltraMode(v)).ultra_mode)} />
      </Row>
      <Row label="Ultra automático" hint="Solo cuando la petición es compleja">
        <Switch label="Ultra automático" on={autoUltra} onChange={async (v) => setAutoUltra((await KokoApiService.toggleAutoUltra(v)).auto_ultra)} />
      </Row>
      <Row label="Modo gaming" hint="Consumo mínimo mientras juegas">
        <Switch label="Gaming" on={gaming} onChange={async (v) => setGaming((await KokoApiService.toggleGamingMode(v)).gaming_mode)} />
      </Row>
      {gaming && (
        <Row label="Modelo de voz en gaming">
          <Select label="Modelo STT gaming" value={gamingStt} options={['tiny', 'base', 'small', 'medium'].map((m) => [m, m])}
            onChange={(v) => { setGamingStt(v); KokoApiService.updateGamingConfig({ stt_model_gaming: v }); }} />
        </Row>
      )}
      <div className="pn-label">Lo que Koko debe saber de ti</div>
      <textarea className="pn-textarea" value={memory} onChange={(e) => setMemory(e.target.value)} rows={4} aria-label="Memoria de Koko" placeholder="Trabajo en diseño, vivo en Madrid, prefiero respuestas cortas…" />
      <button className="iv-btn pn-mt" onClick={async () => show((await KokoApiService.updateCoreMemory(memory)) ? 'Guardado' : 'No se pudo guardar')}>Guardar memoria</button>
    </>
  );
}

function ProfilesSec() {
  const [profiles, setProfiles] = useState<UserProfile[]>([]);
  const [editing, setEditing] = useState<Partial<UserProfile> | null>(null);
  const load = useCallback(async () => setProfiles((await KokoApiService.getProfiles()).profiles), []);
  useEffect(() => { load(); }, [load]);

  if (editing) {
    const f = (k: keyof UserProfile) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setEditing({ ...editing, [k]: e.target.value });
    return (
      <form className="pn-form" onSubmit={async (e) => { e.preventDefault(); await KokoApiService.saveProfile(editing); setEditing(null); load(); }}>
        <input className="pn-input" required placeholder="Nombre" value={editing.name ?? ''} onChange={f('name')} aria-label="Nombre" />
        <input className="pn-input" placeholder="Descripción" value={editing.description ?? ''} onChange={f('description')} aria-label="Descripción" />
        <textarea className="pn-textarea" rows={3} placeholder="Instrucciones para Koko en este perfil" value={editing.system_prompt ?? ''} onChange={f('system_prompt')} aria-label="Instrucciones" />
        <Select label="Voz" value={editing.voice_id ?? 'es-ES-AlvaroNeural'} options={EDGE_TTS_VOICES.map((v) => [v, v.replace('Neural', '')])} onChange={(v) => setEditing({ ...editing, voice_id: v })} />
        <div className="iv-actions"><button type="button" className="iv-btn" onClick={() => setEditing(null)}>Cancelar</button><button className="iv-btn pn-primary">Guardar</button></div>
      </form>
    );
  }
  return (
    <>
      <button className="iv-btn pn-mb" onClick={() => setEditing({})}>Nuevo perfil</button>
      <div className="pn-list">
        {profiles.map((p) => (
          <div key={p.id} className="pn-item pn-item-row" data-on={p.is_active || undefined}>
            <div className="pn-grow"><div className="pn-item-t">{p.name}</div>{p.description && <div className="pn-hint">{p.description}</div>}</div>
            {!p.is_active && <button className="pn-link" onClick={async () => { const a = await KokoApiService.setActiveProfile(p.id); if (a) applyProfile(a); load(); }}>Activar</button>}
            <button className="pn-link" onClick={() => setEditing(p)}>Editar</button>
            {!p.is_active && <button className="pn-x" aria-label={`Borrar ${p.name}`} onClick={async () => { await KokoApiService.deleteProfile(p.id); load(); }}>✕</button>}
          </div>
        ))}
      </div>
    </>
  );
}

function MacrosSec() {
  const [macros, setMacros] = useState<MacroData[]>([]);
  const [editing, setEditing] = useState<{ m: MacroData; original?: string } | null>(null);
  const load = useCallback(async () => setMacros(await KokoApiService.getMacros()), []);
  useEffect(() => { load(); }, [load]);
  if (editing) {
    const m = editing.m;
    return (
      <form className="pn-form" onSubmit={async (e) => { e.preventDefault(); await KokoApiService.saveMacro(m, editing.original); setEditing(null); load(); }}>
        <input className="pn-input" required placeholder="Nombre" value={m.name} onChange={(e) => setEditing({ ...editing, m: { ...m, name: e.target.value } })} aria-label="Nombre" />
        <input className="pn-input" placeholder="Frases que la activan (separadas por ;)" value={m.triggers.join('; ')}
          onChange={(e) => setEditing({ ...editing, m: { ...m, triggers: e.target.value.split(';').map((s) => s.trim()).filter(Boolean) } })} aria-label="Frases" />
        <textarea className="pn-textarea" rows={3} placeholder="Comandos a ejecutar (separados por ;)" value={m.commands.join('; ')}
          onChange={(e) => setEditing({ ...editing, m: { ...m, commands: e.target.value.split(';').map((s) => s.trim()).filter(Boolean) } })} aria-label="Comandos" />
        <div className="iv-actions"><button type="button" className="iv-btn" onClick={() => setEditing(null)}>Cancelar</button><button className="iv-btn pn-primary">Guardar</button></div>
      </form>
    );
  }
  return (
    <>
      <button className="iv-btn pn-mb" onClick={() => setEditing({ m: { name: '', triggers: [], commands: [] } })}>Nueva macro</button>
      <div className="pn-list">
        {macros.map((m) => (
          <div key={m.name} className="pn-item pn-item-row">
            <div className="pn-grow"><div className="pn-item-t">{m.name}</div><div className="pn-hint pn-clamp">{m.triggers.join(' · ')}</div></div>
            <button className="pn-link" onClick={() => setEditing({ m, original: m.name })}>Editar</button>
            <button className="pn-x" aria-label={`Borrar ${m.name}`} onClick={async () => { await KokoApiService.deleteMacro(m.name); load(); }}>✕</button>
          </div>
        ))}
        {!macros.length && <div className="pn-empty">Las macros encadenan varios comandos con una sola frase.</div>}
      </div>
    </>
  );
}

// ---------------------------------------------------------------- plugins
function PluginsTab() {
  const [items, setItems] = useState<ExtensionItem[]>([]);
  const [q, setQ] = useState('');
  const [open, setOpen] = useState<ExtensionItem | null>(null);
  const load = useCallback(async () => setItems(await KokoApiService.listExtensions()), []);
  useEffect(() => { load(); }, [load]);

  if (open) return <PluginDetail item={open} onBack={() => { setOpen(null); load(); }} />;
  const ql = q.toLowerCase();
  const list = items.filter((e) => !ql || `${e.metadata.name} ${e.metadata.description}`.toLowerCase().includes(ql));
  return (
    <>
      <input className="pn-input pn-mb" placeholder="Buscar plugins" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Buscar plugins" />
      <div className="pn-list">
        {list.map((e) => (
          <div key={e.metadata.id} className="pn-item pn-item-row">
            <button className="pn-grow" onClick={() => setOpen(e)}>
              <div className="pn-item-t">{e.metadata.name}</div>
              <div className="pn-hint pn-clamp">{e.enabled && !e.configured ? 'Falta configurarlo · ' : ''}{e.metadata.description}</div>
            </button>
            <Switch label={`Activar ${e.metadata.name}`} on={e.enabled} onChange={async (v) => { await KokoApiService.toggleExtension(e.metadata.id, v); load(); }} />
          </div>
        ))}
        {!list.length && <div className="pn-empty">{items.length ? 'Ningún plugin coincide.' : 'No he podido cargar los plugins. ¿Está Koko en marcha?'}</div>}
      </div>
    </>
  );
}

function PluginDetail({ item, onBack }: { item: ExtensionItem; onBack: () => void }) {
  const fields = item.metadata.config_fields;
  const [form, setForm] = useState<Record<string, any>>(() =>
    Object.fromEntries(fields.map((f) => [f.name, item.config[f.name] === '••••••••' ? '' : item.config[f.name] ?? f.default ?? ''])),
  );
  const [toast, show] = useToast();
  const cleaned = () => Object.fromEntries(Object.entries(form).filter(([k, v]) => !(fields.find((f) => f.name === k)?.type === 'password' && !v)));
  return (
    <div className="pn-form">
      <Toast msg={toast} />
      <button className="pn-link pn-back" onClick={onBack}>← Plugins</button>
      <div className="iv-title">{item.metadata.name}</div>
      <div className="pn-hint pn-mb">{item.metadata.description}</div>
      {fields.map((f) => (
        <label key={f.name} className="pn-field">
          <span>{f.label}{f.required ? ' *' : ''}</span>
          {f.type === 'select' && f.options ? (
            <select className="pn-select" value={form[f.name]} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}>
              {f.options.map((o) => <option key={o}>{o}</option>)}
            </select>
          ) : (
            <input className="pn-input" type={f.type === 'password' ? 'password' : f.type === 'number' ? 'number' : 'text'}
              placeholder={f.type === 'password' && item.config[f.name] ? 'Guardada (escribe para cambiarla)' : f.description ?? ''}
              value={form[f.name]} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} />
          )}
          {f.description && f.type !== 'password' && <span className="pn-hint">{f.description}</span>}
        </label>
      ))}
      {!fields.length && <div className="pn-hint">Este plugin no necesita configuración. Actívalo y pídeselo a Koko.</div>}
      {item.metadata.voice_triggers.length > 0 && <div className="pn-hint">Prueba a decir: “{item.metadata.voice_triggers.slice(0, 2).join('”, “')}”</div>}
      <div className="iv-actions pn-mt">
        {fields.length > 0 && <button className="iv-btn" onClick={async () => { await KokoApiService.configureExtension(item.metadata.id, cleaned()); show('Guardado'); }}>Guardar</button>}
        <button className="iv-btn pn-primary" onClick={async () => {
          if (fields.length) await KokoApiService.configureExtension(item.metadata.id, cleaned());
          const r = await KokoApiService.testExtension(item.metadata.id);
          show(r.message || (r.success ? 'Funciona' : 'Ha fallado'));
        }}>Probar</button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- helpers
export function applyProfile(p: UserProfile) {
  if (p.voice_id) setPref('ttsVoice', p.voice_id);
  if (p.voice_rate) setPref('ttsRate', p.voice_rate);
  if (p.verbosity) setPref('verbosity', p.verbosity);
}

async function exitApp() {
  if ('__TAURI_INTERNALS__' in window) {
    const { invoke } = await import('@tauri-apps/api/core');
    invoke('exit_app');
  }
}
