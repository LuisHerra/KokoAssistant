import React, { useState, useEffect } from 'react';
import {
  Puzzle,
  Mail,
  Calendar,
  FileText,
  Home,
  Webhook,
  Sliders,
  CheckCircle2,
  AlertCircle,
  X,
  Search,
  RefreshCw,
  Zap,
  ExternalLink,
  Copy,
  Check,
  BookOpen,
  Settings,
  Info,
  Play
} from 'lucide-react';
import { KokoApiService, ExtensionItem } from '../services/kokoApi';
import './ExtensionsDrawer.css';

interface ExtensionsDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onTestYouTube?: (data: any) => void;
}

// Crisp official vector brand logos
export const BrandLogos: Record<string, React.ReactNode> = {
  Gmail: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <path fill="#4caf50" d="M45,16.2l-5,2.75l-5,4.75L35,40h7c1.657,0,3-1.343,3-3V16.2z" />
      <path fill="#1e88e5" d="M3,16.2l3.614,1.71L13,23.7V40H6c-1.657,0-3-1.343-3-3V16.2z" />
      <polygon fill="#e53935" points="35,11.2 24,19.45 13,11.2 12,17 13,23.7 24,31.95 35,23.7 36,17" />
      <path fill="#c62828" d="M3,12.298V16.2l10,7.5V11.2L9.876,8.859C8.132,7.553,5.642,8.026,4.408,9.876 C3.517,11.211,3,12.721,3,12.298z" />
      <path fill="#fbc02d" d="M45,12.298V16.2l-10,7.5V11.2l3.124-2.341c1.744-1.306,4.234-0.833,5.468,1.017 C44.483,11.211,45,12.721,45,12.298z" />
    </svg>
  ),
  Mail: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <path fill="#0078d4" d="M41,8H17c-1.1,0-2,0.9-2,2v28c0,1.1,0.9,2,2,2h24c1.1,0,2-0.9,2-2V10C43,8.9,42.1,8,41,8z" />
      <path fill="#ffffff" opacity="0.25" d="M29,26l14-9.3V10c0-1.1-0.9-2-2-2H17c-1.1,0-2,0.9-2,2v6.7L29,26z" />
      <polygon fill="#106ebe" points="29,26 43,16.7 43,38 29,38" />
      <polygon fill="#005a9e" points="29,26 15,16.7 15,38 29,38" />
      <polygon fill="#2886de" points="29,26 15,38 43,38" />
      <rect x="5" y="14" width="18" height="20" rx="3" fill="#0078d4" />
      <circle cx="14" cy="24" r="5" fill="#ffffff" />
    </svg>
  ),
  Youtube: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <path fill="#FF0000" d="M43.2,12.8c-0.5-1.9-2-3.4-3.9-3.9C35.9,8,24,8,24,8s-11.9,0-15.3,0.9c-1.9,0.5-3.4,2-3.9,3.9C4,16.3,4,24,4,24s0,7.7,0.8,11.2c0.5,1.9,2,3.4,3.9,3.9C12.1,40,24,40,24,40s11.9,0,15.3-0.9c1.9-0.5,3.4-2,3.9-3.9C44,31.7,44,24,44,24S44,16.3,43.2,12.8z" />
      <polygon fill="#FFFFFF" points="20,31 31.5,24 20,17" />
    </svg>
  ),
  Calendar: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="7" fill="#4285F4" />
      <path d="M6,16 L42,16 L42,36 C42,39.3 39.3,42 36,42 L12,42 C8.7,42 6,39.3 6,36 L6,16 Z" fill="#FFFFFF" />
      <text x="24" y="33" textAnchor="middle" fill="#4285F4" fontSize="16" fontWeight="bold" fontFamily="system-ui, sans-serif">31</text>
      <rect x="12" y="3" width="4" height="6" rx="2" fill="#EA4335" />
      <rect x="32" y="3" width="4" height="6" rx="2" fill="#EA4335" />
    </svg>
  ),
  FileText: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="8" fill="#111827" />
      <path d="M15,14 L20,14 L30,29 L30,14 L34,14 L34,34 L29,34 L19,19 L19,34 L15,34 Z" fill="#FFFFFF" />
    </svg>
  ),
  Home: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <circle cx="24" cy="24" r="21" fill="#03A9F4" />
      <path d="M24,10 L11,21 L14,21 L14,35 L21,35 L21,26 L27,26 L27,35 L34,35 L34,21 L37,21 Z" fill="#FFFFFF" />
      <circle cx="24" cy="18" r="2.5" fill="#03A9F4" />
    </svg>
  ),
  Webhook: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <circle cx="24" cy="24" r="21" fill="#8B5CF6" />
      <circle cx="15" cy="24" r="4" fill="#FFFFFF" />
      <circle cx="33" cy="16" r="4" fill="#FFFFFF" />
      <circle cx="33" cy="32" r="4" fill="#FFFFFF" />
      <line x1="18" y1="22" x2="30" y2="17" stroke="#FFFFFF" strokeWidth="2.5" />
      <line x1="18" y1="26" x2="30" y2="31" stroke="#FFFFFF" strokeWidth="2.5" />
    </svg>
  ),
  KokoMusic: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="10" fill="linear-gradient(135deg, #10b981 0%, #84cc16 100%)" />
      <circle cx="18" cy="32" r="5" fill="#FFFFFF" />
      <circle cx="32" cy="28" r="5" fill="#FFFFFF" />
      <path d="M23,32 L23,16 L37,12 L37,28" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <polygon points="23,16 37,12 37,17 23,21" fill="#FFFFFF" />
    </svg>
  ),
  AirMe: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <circle cx="24" cy="24" r="21" fill="#06B6D4" />
      <path d="M24,12 L35,22 L27,22 L27,34 L21,34 L21,22 L13,22 Z" fill="#FFFFFF" />
      <path d="M12,38 L36,38" stroke="#FFFFFF" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  ),
  Papers: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="8" fill="#6366F1" />
      <path d="M14,14 L30,14 L34,18 L34,34 L14,34 Z" fill="#FFFFFF" />
      <line x1="18" y1="20" x2="26" y2="20" stroke="#6366F1" strokeWidth="2" strokeLinecap="round" />
      <line x1="18" y1="25" x2="30" y2="25" stroke="#6366F1" strokeWidth="2" strokeLinecap="round" />
      <line x1="18" y1="30" x2="28" y2="30" stroke="#6366F1" strokeWidth="2" strokeLinecap="round" />
      <circle cx="33" cy="33" r="5.5" fill="#F59E0B" />
      <text x="33" y="37" textAnchor="middle" fill="#FFFFFF" fontSize="9" fontWeight="bold" fontFamily="system-ui">?</text>
    </svg>
  ),
  iDo: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="9" fill="#F59E0B" />
      <circle cx="24" cy="24" r="13" fill="#FFFFFF" />
      <path d="M18,24 L22,28 L30,19" stroke="#F59E0B" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <polygon points="36,10 38,14 42,14 39,17 40,21 36,19 32,21 33,17 30,14 34,14" fill="#EF4444" />
    </svg>
  ),
  Wallcraft: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="9" fill="#8B5CF6" />
      <rect x="12" y="12" width="10" height="8" rx="2" fill="#FFFFFF" />
      <rect x="26" y="12" width="10" height="8" rx="2" fill="#FFFFFF" />
      <rect x="19" y="28" width="10" height="8" rx="2" fill="#FFFFFF" />
      <line x1="17" y1="20" x2="24" y2="28" stroke="#FFFFFF" strokeWidth="2" />
      <line x1="31" y1="20" x2="24" y2="28" stroke="#FFFFFF" strokeWidth="2" />
    </svg>
  ),
  Kokomo: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="9" fill="#0D9488" />
      <rect x="12" y="12" width="24" height="8" rx="2" fill="#FFFFFF" opacity="0.3" />
      <text x="24" y="18" textAnchor="middle" fill="#FFFFFF" fontSize="7" fontWeight="bold">COCOMO II</text>
      <circle cx="16" cy="27" r="2.5" fill="#FFFFFF" />
      <circle cx="24" cy="27" r="2.5" fill="#FFFFFF" />
      <circle cx="32" cy="27" r="2.5" fill="#FFFFFF" />
      <circle cx="16" cy="35" r="2.5" fill="#FFFFFF" />
      <circle cx="24" cy="35" r="2.5" fill="#FFFFFF" />
      <rect x="29.5" y="32.5" width="5" height="5" rx="1" fill="#FFFFFF" />
    </svg>
  ),
  GoogleMaps: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <path fill="#4285F4" d="M24,4 C14.6,4 7,11.6 7,21 C7,33.5 24,44 24,44 C24,44 41,33.5 41,21 C41,11.6 33.4,4 24,4 Z" />
      <circle cx="24" cy="20" r="7" fill="#FFFFFF" />
      <circle cx="24" cy="20" r="3.5" fill="#EA4335" />
    </svg>
  ),
  Spotify: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <circle cx="24" cy="24" r="21" fill="#1DB954" />
      <path d="M33.5,21.5 C27.5,18 17.5,17.5 11.5,19.5 C10.5,19.8 9.5,19.2 9.2,18.2 C8.9,17.2 9.5,16.2 10.5,15.9 C17.5,13.6 28.5,14.1 35.5,18.2 C36.5,18.8 36.8,20.1 36.2,21 C35.6,22 34.4,22.2 33.5,21.5 Z" fill="#FFFFFF" />
      <path d="M31,26.5 C26,23.5 17.5,22.5 12,24 C11.2,24.3 10.4,23.8 10.2,23 C9.9,22.2 10.4,21.4 11.2,21.2 C17.7,19.4 27,20.6 32.8,24.1 C33.5,24.5 33.8,25.5 33.3,26.2 C32.9,27 31.8,27.1 31,26.5 Z" fill="#FFFFFF" />
      <path d="M28.5,31 C24.5,28.5 17.5,28 13,29.2 C12.3,29.4 11.6,29 11.4,28.3 C11.2,27.6 11.6,26.9 12.3,26.7 C17.8,25.3 25.5,26 30.1,28.8 C30.7,29.2 30.9,30 30.5,30.7 C30.1,31.3 29.2,31.5 28.5,31 Z" fill="#FFFFFF" />
    </svg>
  ),
  FinanceCrypto: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="9" fill="#10B981" />
      <path d="M12,32 L20,24 L27,31 L36,16" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <polyline points="29,16 36,16 36,23" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none" />
    </svg>
  ),
  GoogleTranslate: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="8" fill="#4285F4" />
      <text x="18" y="27" textAnchor="middle" fill="#FFFFFF" fontSize="16" fontWeight="bold" fontFamily="system-ui, sans-serif">文</text>
      <text x="31" y="34" textAnchor="middle" fill="#FFFFFF" fontSize="15" fontWeight="bold" fontFamily="system-ui, sans-serif">A</text>
      <line x1="24" y1="12" x2="24" y2="36" stroke="rgba(255,255,255,0.4)" strokeWidth="1.5" strokeDasharray="2,2" />
    </svg>
  ),
  MediaDownloader: (
    <svg viewBox="0 0 48 48" width="22" height="22" className="brand-logo-svg">
      <rect x="6" y="6" width="36" height="36" rx="9" fill="linear-gradient(135deg, #EF4444 0%, #F97316 100%)" />
      <path d="M24,14 L24,28" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" />
      <path d="M17,23 L24,30 L31,23" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <path d="M14,34 L34,34" stroke="#FFFFFF" strokeWidth="3" strokeLinecap="round" />
    </svg>
  ),
};

const EXTENSION_COMMAND_GUIDES: Record<
  string,
  {
    description: string;
    tips?: string;
    commands: { phrase: string; detail: string }[];
  }
> = {
  gmail_manager: {
    description: 'Consulta correos de hoy, clasifica por importancia, organiza carpetas y redacta emails.',
    commands: [
      { phrase: 'Tengo correos nuevos hoy', detail: 'Filtra únicamente los correos no leídos recibidos hoy.' },
      { phrase: 'Clasifica mis correos y muévelos a carpetas', detail: 'Organiza por categoría y traslada a sus carpetas correspondientes.' },
      { phrase: 'Clasifica y etiqueta los correos importantes', detail: 'Aplica etiquetas de prioridad en Gmail.' },
      { phrase: 'Envía un email a usuario@gmail.com', detail: 'Redacta y envía un correo formal con IA.' },
    ],
  },
  email_custom: {
    description: 'Conexión universal para Outlook, Office 365, Yahoo Mail, iCloud o servidores IMAP/SMTP.',
    commands: [
      { phrase: 'Revisa mis correos de Outlook', detail: 'Consulta los mensajes no leídos vía IMAP.' },
      { phrase: 'Envía un correo de trabajo a destino@empresa.com', detail: 'Envía un mensaje saliente vía SMTP.' },
    ],
  },
  youtube: {
    description: 'Reproduce vídeos, trailers y canales en una ventana flotante sin salir de tu espacio de trabajo.',
    commands: [
      { phrase: 'Pon en YouTube música lo-fi', detail: 'Reproduce listas o temas en ventana flotante.' },
      { phrase: 'Abre el último vídeo de Ibai', detail: 'Localiza y reproduce el vídeo más reciente del canal.' },
    ],
  },
  calendar_agenda: {
    description: 'Gestión de agenda y eventos diarios con recordatorios automáticos.',
    commands: [
      { phrase: '¿Qué tengo hoy?', detail: 'Resume las citas y reuniones programadas para hoy.' },
      { phrase: 'Agenda una reunión mañana a las 10:00', detail: 'Crea un nuevo evento con hora y fecha.' },
    ],
  },
  notion_manager: {
    description: 'Crea notas, registra tareas y consulta información en tus páginas de Notion.',
    commands: [
      { phrase: 'Añade una tarea a Notion: Revisar informe', detail: 'Crea un nuevo ítem en tu base de datos.' },
      { phrase: 'Consulta mis notas de proyecto en Notion', detail: 'Busca contenido almacenado en tus páginas.' },
    ],
  },
  home_assistant: {
    description: 'Control de iluminación, climatización y escenas en tu hogar conectado.',
    commands: [
      { phrase: 'Enciende las luces del salón', detail: 'Conmuta las luces de la estancia.' },
      { phrase: 'Pon la temperatura a 22 grados', detail: 'Ajusta el termostato inteligente.' },
    ],
  },
  webhook_manager: {
    description: 'Disparador de Webhooks HTTP para conectar con Zapier, Make, n8n o APIs propias.',
    commands: [
      { phrase: 'Dispara el webhook de despliegue', detail: 'Envía una petición POST al endpoint configurado.' },
    ],
  },
  kokomusic: {
    description: 'Streaming, grabación de estudio, estadísticas y modulación vocal autotune.',
    commands: [
      { phrase: 'Pon en kokomusic música lo-fi', detail: 'Reproduce música en streaming de alta calidad.' },
      { phrase: 'Graba mi voz en kokomusic', detail: 'Inicia la grabación en el estudio de KokoMusic.' },
      { phrase: 'Estadísticas de kokomusic', detail: 'Consulta horas de escucha y géneros favoritos.' },
    ],
  },
  airme: {
    description: 'Transferencia relámpago estilo AirDrop con caducidad y Cloud Drive en Modo Ultra.',
    commands: [
      { phrase: 'Envía este archivo por airme', detail: 'Prepara transferencia inalámbrica instantánea.' },
      { phrase: 'Transfiere a mi móvil por airme', detail: 'Genera enlace temporal para descarga en smartphone.' },
    ],
  },
  papers_discovery: {
    description: 'Descubrimiento automatizado de papers científicos (arXiv, OpenAlex) y alertas diarias.',
    commands: [
      { phrase: 'Busca papers sobre modelos de difusión', detail: 'Consulta y resume las publicaciones más citadas.' },
      { phrase: 'Avísame si sale un nuevo paper de LLMs', detail: 'Crea una alerta de suscripción diaria.' },
    ],
  },
  ido_tasks: {
    description: 'Gestor de tareas minimalista con sugerencias de IA, plantillas y rachas con XP.',
    commands: [
      { phrase: 'Añade una tarea a ido: Finalizar entrega', detail: 'Crea una nueva tarea inteligente.' },
      { phrase: 'Cuántos puntos llevo en ido', detail: 'Muestra tus puntos de experiencia y racha activa.' },
    ],
  },
  wallcraft: {
    description: 'Pizarra infinita (canvas) para mapas de conocimiento y estructuración de proyectos.',
    commands: [
      { phrase: 'Crea un proyecto en wallcraft llamado Arquitectura', detail: 'Inicializa un lienzo infinito.' },
      { phrase: 'Añade esta información al canvas de wallcraft', detail: 'Inserta tarjetas conectadas en el lienzo.' },
    ],
  },
  kokomo_cost: {
    description: 'Calculadora predictiva de costes de software COCOMO II y diagramas ERD interactivos.',
    commands: [
      { phrase: 'Calcula el coste con kokomo para 15 KLOC', detail: 'Estima esfuerzo, meses y presupuesto.' },
      { phrase: 'Genera el diagrama ERD en kokomo', detail: 'Visualiza el esquema entidad-relación.' },
    ],
  },
  google_maps: {
    description: 'Búsqueda de lugares, comercios cercanos, restaurantes y navegación en tiempo real con Google Maps.',
    commands: [
      { phrase: 'Cómo llegar al aeropuerto en Google Maps', detail: 'Calcula y abre la ruta de navegación en directo.' },
      { phrase: 'Dónde hay una farmacia cerca', detail: 'Encuentra establecimientos y comercios próximos con Serper Places.' },
      { phrase: 'Busca restaurantes italianos en Maps', detail: 'Localiza y valora lugares con reseñas y teléfonos.' },
    ],
  },
  spotify: {
    description: 'Reproduce playlists, podcasts, álbumes y canciones favoritas directamente en Spotify.',
    commands: [
      { phrase: 'Pon en Spotify música para estudiar', detail: 'Inicia reproducción en tu app o web player de Spotify.' },
      { phrase: 'Reproduce Bad Bunny en Spotify', detail: 'Busca y abre la discografía del artista.' },
    ],
  },
  finance_crypto: {
    description: 'Cotizaciones en tiempo real de Bitcoin, Ethereum, acciones de bolsa y conversión de divisas.',
    commands: [
      { phrase: 'Cuánto vale el Bitcoin hoy', detail: 'Consulta cotización y variación porcentual en 24h vía CoinGecko.' },
      { phrase: 'A cuánto está el dólar en euros', detail: 'Muestra el tipo de cambio oficial del mercado de divisas.' },
      { phrase: 'Precio de Ethereum en euros', detail: 'Cotización de ETH en tiempo real.' },
      { phrase: 'Cotización de Solana', detail: 'Muestra el valor actual y evolución de SOL.' },
      { phrase: 'Convierte 150 dólares a euros', detail: 'Conversión rápida de moneda internacional.' },
    ],
  },
  google_translate: {
    description: 'Traducción instantánea de textos, frases y conversaciones a más de 50 idiomas con Google Translate.',
    commands: [
      { phrase: 'Traduce al inglés cómo llego a la estación', detail: 'Traduce instantáneamente y muestra el texto.' },
      { phrase: 'Cómo se dice buenos días en japonés', detail: 'Responde con la traducción y pronunciación fonética.' },
      { phrase: 'Traduce al francés este mensaje', detail: 'Traduce texto o contenido seleccionado.' },
    ],
  },
  media_downloader: {
    description: 'Descarga vídeos de YouTube o extrae pistas de audio (MP3/M4A) a tu carpeta de Descargas o Música con yt-dlp.',
    tips: 'Dicta o escribe la URL del vídeo o canción para iniciar la descarga local automáticamente.',
    commands: [
      { phrase: 'descarga este video https://www.youtube.com/watch?v=5RQiMbJMtnc', detail: 'Descarga el archivo de vídeo completo en máxima resolución.' },
      { phrase: 'descarga el audio de este video https://www.youtube.com/watch?v=5RQiMbJMtnc', detail: 'Extrae y guarda la pista de audio MP3 en la carpeta Música.' },
      { phrase: 'descarga la música de https://youtu.be/5RQiMbJMtnc', detail: 'Descarga la canción del enlace multimedia.' },
      { phrase: 'descargar video de youtube https://www.youtube.com/watch?v=5RQiMbJMtnc', detail: 'Guarda el vídeo de YouTube en tu carpeta de Descargas.' },
    ],
  },
};

const EMAIL_PROVIDER_PRESETS = [
  {
    name: 'Outlook / 365',
    smtp_server: 'smtp.office365.com',
    smtp_port: 587,
    imap_server: 'outlook.office365.com',
    imap_port: 993,
  },
  {
    name: 'Yahoo Mail',
    smtp_server: 'smtp.mail.yahoo.com',
    smtp_port: 587,
    imap_server: 'imap.mail.yahoo.com',
    imap_port: 993,
  },
  {
    name: 'iCloud',
    smtp_server: 'smtp.mail.me.com',
    smtp_port: 587,
    imap_server: 'imap.mail.me.com',
    imap_port: 993,
  },
];

export function ExtensionsDrawer({ isOpen, onClose, onTestYouTube }: ExtensionsDrawerProps) {
  const [extensions, setExtensions] = useState<ExtensionItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');

  // Configuration & Guides modal state
  const [activeExt, setActiveExt] = useState<ExtensionItem | null>(null);
  const [modalTab, setModalTab] = useState<'config' | 'guide'>('config');
  const [configForm, setConfigForm] = useState<Record<string, any>>({});
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean; message: string } | null>(null);
  const [copiedPhrase, setCopiedPhrase] = useState<string | null>(null);

  const fetchExtensions = async () => {
    setLoading(true);
    try {
      const list = await KokoApiService.listExtensions();
      setExtensions(list);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      fetchExtensions();
    }
  }, [isOpen]);

  const handleToggle = async (ext: ExtensionItem) => {
    const newState = !ext.enabled;
    // Optimistic UI update
    setExtensions((prev) =>
      prev.map((e) => (e.metadata.id === ext.metadata.id ? { ...e, enabled: newState } : e))
    );
    const ok = await KokoApiService.toggleExtension(ext.metadata.id, newState);
    if (!ok && newState) {
      setExtensions((prev) =>
        prev.map((e) => (e.metadata.id === ext.metadata.id ? { ...e, enabled: false } : e))
      );
    }
  };

  const handleOpenConfig = (ext: ExtensionItem, defaultTab: 'config' | 'guide' = 'config') => {
    setActiveExt(ext);
    setModalTab(defaultTab);
    setConfigForm({ ...ext.config });
    setTestResult(null);
  };

  const handleSaveConfig = async () => {
    if (!activeExt) return;
    setSaving(true);
    try {
      const updated = await KokoApiService.configureExtension(activeExt.metadata.id, configForm);
      if (updated) {
        setExtensions((prev) =>
          prev.map((e) => (e.metadata.id === activeExt.metadata.id ? updated : e))
        );
        setActiveExt(updated);
      }
    } finally {
      setSaving(false);
    }
  };

  const handleTestConnection = async () => {
    if (!activeExt) return;
    setTesting(true);
    setTestResult(null);
    try {
      await KokoApiService.configureExtension(activeExt.metadata.id, configForm);
      const res = await KokoApiService.testExtension(activeExt.metadata.id);
      setTestResult(res);
    } finally {
      setTesting(false);
    }
  };

  const handleCopyPhrase = (phrase: string) => {
    navigator.clipboard.writeText(phrase);
    setCopiedPhrase(phrase);
    setTimeout(() => setCopiedPhrase(null), 1800);
  };

  const renderIcon = (iconName: string, id?: string) => {
    if (iconName === 'Gmail' || id === 'gmail_manager') return BrandLogos.Gmail;
    if (iconName === 'Youtube' || id === 'youtube') return BrandLogos.Youtube;
    if (iconName === 'Mail' || id === 'email_custom' || id === 'email_manager') return BrandLogos.Mail;
    if (iconName === 'Calendar' || id === 'calendar_agenda') return BrandLogos.Calendar;
    if (iconName === 'FileText' || id === 'notion_manager') return BrandLogos.FileText;
    if (iconName === 'Home' || id === 'home_assistant') return BrandLogos.Home;
    if (iconName === 'Webhook' || id === 'webhook_manager') return BrandLogos.Webhook;
    if (iconName === 'KokoMusic' || id === 'kokomusic') return BrandLogos.KokoMusic;
    if (iconName === 'AirMe' || id === 'airme') return BrandLogos.AirMe;
    if (iconName === 'Papers' || id === 'papers_discovery') return BrandLogos.Papers;
    if (iconName === 'iDo' || id === 'ido_tasks') return BrandLogos.iDo;
    if (iconName === 'Wallcraft' || id === 'wallcraft') return BrandLogos.Wallcraft;
    if (iconName === 'Kokomo' || id === 'kokomo_cost') return BrandLogos.Kokomo;
    if (iconName === 'MapPin' || id === 'google_maps') return BrandLogos.GoogleMaps;
    if (iconName === 'Music' || id === 'spotify') return BrandLogos.Spotify;
    if (iconName === 'TrendingUp' || id === 'finance_crypto') return BrandLogos.FinanceCrypto;
    if (iconName === 'Languages' || id === 'google_translate') return BrandLogos.GoogleTranslate;
    if (iconName === 'DownloadCloud' || id === 'media_downloader' || iconName === 'MediaDownloader') return BrandLogos.MediaDownloader;

    switch (iconName) {
      case 'Mail': return <Mail size={18} />;
      case 'Calendar': return <Calendar size={18} />;
      case 'FileText': return <FileText size={18} />;
      case 'Home': return <Home size={18} />;
      case 'Webhook': return <Webhook size={18} />;
      default: return <Puzzle size={18} />;
    }
  };

  const filteredExtensions = extensions.filter((ext) => {
    const matchesCat = categoryFilter === 'all' || ext.metadata.category === categoryFilter;
    const matchesSearch =
      !searchQuery.trim() ||
      ext.metadata.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      ext.metadata.description.toLowerCase().includes(searchQuery.toLowerCase()) ||
      ext.metadata.voice_triggers.some((t) => t.toLowerCase().includes(searchQuery.toLowerCase()));
    return matchesCat && matchesSearch;
  });

  if (!isOpen) return null;

  return (
    <div className="extensions-drawer-backdrop" onClick={onClose}>
      <div className="extensions-drawer-panel" onClick={(e) => e.stopPropagation()}>
        {/* COMPACT MINIMALIST HEADER */}
        <div className="extensions-drawer-header">
          <div className="extensions-header-title">
            <h3>Extensiones</h3>
            <span className="extensions-count-tag">{extensions.filter((e) => e.enabled).length} activas</span>
          </div>
          <button className="extensions-close-btn" onClick={onClose} title="Cerrar">
            <X size={16} />
          </button>
        </div>

        {/* SEARCH & CLEAN HORIZONTAL CATEGORIES */}
        <div className="extensions-controls">
          <div className="extensions-search-box">
            <Search size={14} className="search-icon" />
            <input
              type="text"
              placeholder="Buscar extensión o comando..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="extensions-search-input"
            />
            {searchQuery && (
              <button className="search-clear-btn" onClick={() => setSearchQuery('')}>
                <X size={12} />
              </button>
            )}
          </div>

          <div className="extensions-category-pills">
            {[
              { id: 'all', label: 'Todas' },
              { id: 'koko_environment', label: 'KokoEnvironment' },
              { id: 'communication', label: 'Email' },
              { id: 'media', label: 'Media' },
              { id: 'productivity', label: 'Productividad' },
              { id: 'smart_home', label: 'Domótica' },
              { id: 'developer', label: 'Webhooks' },
            ].map((cat) => (
              <button
                key={cat.id}
                className={`cat-pill ${categoryFilter === cat.id ? 'active' : ''}`}
                onClick={() => setCategoryFilter(cat.id)}
              >
                {cat.label}
              </button>
            ))}
          </div>
        </div>

        {/* EXTENSION GRID - CLEAN & MINIMAL */}
        <div className="extensions-list-container">
          {loading && extensions.length === 0 ? (
            <div className="extensions-loading">
              <RefreshCw size={20} className="spin-icon" />
              <span>Cargando...</span>
            </div>
          ) : filteredExtensions.length === 0 ? (
            <div className="extensions-empty">
              <Puzzle size={28} />
              <span>No se encontraron extensiones</span>
            </div>
          ) : (
            <div className="extensions-grid">
              {filteredExtensions.map((ext) => (
                <div
                  key={ext.metadata.id}
                  className={`extension-card ${ext.enabled ? 'enabled' : 'disabled'}`}
                  onClick={() => handleOpenConfig(ext, ext.metadata.config_fields.length > 0 ? 'config' : 'guide')}
                >
                  <div className="extension-avatar">
                    {renderIcon(ext.metadata.icon, ext.metadata.id)}
                  </div>

                  <div className="extension-info">
                    <div className="extension-title-row">
                      <span className="extension-name">{ext.metadata.name.replace(' (KokoEnvironment)', '')}</span>
                      {ext.configured && ext.enabled && <span className="badge-dot" title="Configurada y lista" />}
                    </div>
                    <p className="extension-desc">{ext.metadata.description}</p>
                  </div>

                  <div className="extension-actions" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      className="extension-gear-btn"
                      onClick={() => handleOpenConfig(ext, 'config')}
                      title="Configurar y ver comandos"
                    >
                      <Sliders size={13} />
                    </button>

                    <label className="switch" title={ext.enabled ? 'Desactivar' : 'Activar'}>
                      <input
                        type="checkbox"
                        checked={ext.enabled}
                        onChange={() => handleToggle(ext)}
                      />
                      <span className="slider round"></span>
                    </label>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* CONFIGURATION & GUIDES MODAL */}
        {activeExt && (
          <div className="ext-config-modal-overlay" onClick={() => setActiveExt(null)}>
            <div className="ext-config-modal" onClick={(e) => e.stopPropagation()}>
              <div className="ext-config-header">
                <div className="ext-config-title-group">
                  <div className="ext-config-icon">
                    {renderIcon(activeExt.metadata.icon, activeExt.metadata.id)}
                  </div>
                  <div>
                    <h4>{activeExt.metadata.name}</h4>
                    <span className="ext-config-category">{activeExt.metadata.category}</span>
                  </div>
                </div>
                <button className="ext-config-close" onClick={() => setActiveExt(null)}>
                  <X size={15} />
                </button>
              </div>

              {/* TABS */}
              <div className="ext-modal-tabs">
                {activeExt.metadata.config_fields.length > 0 && (
                  <button
                    type="button"
                    className={`modal-tab-btn ${modalTab === 'config' ? 'active' : ''}`}
                    onClick={() => setModalTab('config')}
                  >
                    <Settings size={13} /> Configuración
                  </button>
                )}
                {(() => {
                  const guideCmds = EXTENSION_COMMAND_GUIDES[activeExt.metadata.id]?.commands;
                  const totalCmdsCount = guideCmds ? guideCmds.length : activeExt.metadata.voice_triggers.length;
                  return (
                    <button
                      type="button"
                      className={`modal-tab-btn ${modalTab === 'guide' ? 'active' : ''}`}
                      onClick={() => setModalTab('guide')}
                    >
                      <BookOpen size={13} /> Comandos ({totalCmdsCount})
                    </button>
                  );
                })()}
              </div>

              <div className="ext-config-body">
                {modalTab === 'config' && activeExt.metadata.config_fields.length > 0 ? (
                  <>
                    {/* GMAIL HELPER */}
                    {activeExt.metadata.id === 'gmail_manager' && (
                      <div className="ext-provider-help-box">
                        <div className="help-box-header">
                          <Info size={14} />
                          <span>Google App Password (16 caracteres)</span>
                        </div>
                        <p>
                          Genera tu clave en{' '}
                          <a
                            href="https://myaccount.google.com/security"
                            target="_blank"
                            rel="noreferrer"
                            className="help-link"
                          >
                            myaccount.google.com/security <ExternalLink size={10} />
                          </a>{' '}
                          &gt; Contraseñas de aplicaciones.
                        </p>
                      </div>
                    )}

                    {/* CUSTOM EMAIL PRESETS */}
                    {(activeExt.metadata.id === 'email_custom' || activeExt.metadata.id === 'email_manager') && (
                      <div className="ext-preset-selector">
                        <span className="preset-label">Preajustes rápidos:</span>
                        <div className="preset-buttons">
                          {EMAIL_PROVIDER_PRESETS.map((preset) => (
                            <button
                              key={preset.name}
                              type="button"
                              className="preset-btn"
                              onClick={() => {
                                setConfigForm({
                                  ...configForm,
                                  smtp_server: preset.smtp_server,
                                  smtp_port: preset.smtp_port,
                                  imap_server: preset.imap_server,
                                  imap_port: preset.imap_port,
                                });
                              }}
                            >
                              {preset.name}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {activeExt.metadata.config_fields.map((field) => (
                      <div key={field.name} className="ext-field-group">
                        <label className="ext-field-label">
                          {field.label} {field.required && <span className="req-star">*</span>}
                        </label>
                        {field.description && (
                          <span className="ext-field-desc">{field.description}</span>
                        )}

                        {field.type === 'select' && field.options ? (
                          <select
                            className="ext-field-input"
                            value={configForm[field.name] ?? field.default ?? field.options[0]}
                            onChange={(e) =>
                              setConfigForm({ ...configForm, [field.name]: e.target.value })
                            }
                          >
                            {field.options.map((opt) => (
                              <option key={opt} value={opt}>
                                {opt}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input
                            type={field.type === 'password' ? 'password' : 'text'}
                            className="ext-field-input"
                            placeholder={field.default !== undefined ? String(field.default) : ''}
                            value={configForm[field.name] ?? ''}
                            onChange={(e) =>
                              setConfigForm({ ...configForm, [field.name]: e.target.value })
                            }
                          />
                        )}
                      </div>
                    ))}

                    {testResult && (
                      <div className={`ext-test-result ${testResult.success ? 'success' : 'error'}`}>
                        {testResult.success ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
                        <span>{testResult.message}</span>
                      </div>
                    )}
                  </>
                ) : (
                  /* CLEAN COMMANDS LIST */
                  <div className="ext-guide-content">
                    {EXTENSION_COMMAND_GUIDES[activeExt.metadata.id] ? (
                      <div className="guide-commands-list">
                        {EXTENSION_COMMAND_GUIDES[activeExt.metadata.id].commands.map((cmd, i) => (
                          <div key={i} className="guide-command-item">
                            <div className="command-phrase-row">
                              <span className="command-phrase">"{cmd.phrase}"</span>
                              <button
                                type="button"
                                className="copy-phrase-btn"
                                onClick={() => handleCopyPhrase(cmd.phrase)}
                                title="Copiar comando"
                              >
                                {copiedPhrase === cmd.phrase ? <Check size={12} color="#059669" /> : <Copy size={12} />}
                              </button>
                            </div>
                            <span className="command-detail">{cmd.detail}</span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="guide-commands-list">
                        {activeExt.metadata.voice_triggers.map((trig, i) => (
                          <div key={i} className="guide-command-item">
                            <div className="command-phrase-row">
                              <span className="command-phrase">"{trig}"</span>
                              <button
                                type="button"
                                className="copy-phrase-btn"
                                onClick={() => handleCopyPhrase(trig)}
                                title="Copiar comando"
                              >
                                {copiedPhrase === trig ? <Check size={12} color="#059669" /> : <Copy size={12} />}
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* KEYWORDS / VOICE TRIGGERS BADGES */}
                    {activeExt.metadata.voice_triggers && activeExt.metadata.voice_triggers.length > 0 && (
                      <div style={{ marginTop: 14, paddingTop: 10, borderTop: '1px dashed #e2e8f0' }}>
                        <span style={{ fontSize: 11, fontWeight: 600, color: '#64748b', display: 'block', marginBottom: 6 }}>
                          Palabras clave y activadores por voz ({activeExt.metadata.voice_triggers.length}):
                        </span>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
                          {activeExt.metadata.voice_triggers.map((trig, idx) => (
                            <span
                              key={idx}
                              style={{
                                fontSize: 10.5,
                                padding: '2px 7px',
                                background: '#f8fafc',
                                color: '#475569',
                                borderRadius: 4,
                                border: '1px solid #e2e8f0',
                                fontWeight: 500,
                              }}
                            >
                              {trig}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="ext-config-footer">
                {modalTab === 'config' && activeExt.metadata.config_fields.length > 0 ? (
                  <button
                    type="button"
                    className="ext-test-btn"
                    onClick={handleTestConnection}
                    disabled={testing}
                  >
                    <Zap size={13} />
                    {testing ? 'Comprobando...' : 'Probar'}
                  </button>
                ) : activeExt.metadata.id === 'youtube' && onTestYouTube ? (
                  <button
                    type="button"
                    className="ext-test-btn"
                    onClick={() => {
                      onTestYouTube({
                        videoId: 'jfKfPfyJRdk',
                        embedUrl: 'https://www.youtube-nocookie.com/embed/jfKfPfyJRdk?autoplay=1',
                        title: 'Lofi Girl - beats to relax/study to',
                        channel: 'Lofi Girl',
                        url: 'https://www.youtube.com/watch?v=jfKfPfyJRdk',
                      });
                      setActiveExt(null);
                      onClose();
                    }}
                    style={{ background: 'rgba(239, 68, 68, 0.1)', color: '#EF4444', borderColor: 'rgba(239, 68, 68, 0.3)' }}
                  >
                    <Play size={13} />
                    Probar Reproductor Flotante
                  </button>
                ) : <div />}

                <div className="ext-config-actions-right">
                  <button
                    type="button"
                    className="ext-cancel-btn"
                    onClick={() => setActiveExt(null)}
                  >
                    Cerrar
                  </button>
                  {modalTab === 'config' && activeExt.metadata.config_fields.length > 0 && (
                    <button
                      type="button"
                      className="ext-save-btn"
                      onClick={handleSaveConfig}
                      disabled={saving}
                    >
                      {saving ? 'Guardando...' : 'Guardar'}
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
