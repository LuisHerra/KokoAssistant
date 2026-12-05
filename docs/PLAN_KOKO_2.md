# Koko 2.0 — Plan de implementación

> Objetivo: llevar KokoAssistant al nivel de Nixi (heynixi.app) o por encima, con una **capa base local y offline** sólida, **BYOK** como mejora opcional y **integración real** con el ecosistema Koko (KokoMusic, AirMe, KMovie, KOutfit, KokoAI).
>
> Fecha: 2026-12-04 · Estado de partida: commit `4ca39a9` ("Primera version disponible para testers").

---

## 1. Punto de partida

### 1.1 Qué es Nixi (la referencia)

| Aspecto | Nixi |
|---|---|
| Plataforma | Solo Windows 10/11 (beta), Mac "próximamente". 8 GB RAM recomendados, GPU opcional, ~4 GB de disco |
| UX | Una "notch" negra fija en la parte superior de la pantalla. Tres modos separados: **Dictar**, **Comando** y **Escribir** |
| Dictado | Se activa con Alt Derecho. Modo *Clean* (quita muletillas, puntúa, entiende autocorrecciones) y modo *Polished* (pasa por un LLM local). Diccionario personal y sin límite de palabras |
| Comandos | Conjunto cerrado: abrir apps y webs, temporizadores, recordatorios, volumen, música, listas, buscar archivos, búsqueda web, preguntas sobre la pantalla |
| Extras | Tarjeta de música con la pista que suena en Windows, **Shelf** (soltar archivos ahí) y palabra de activación |
| IA | STT local y LLM local *Small/Standard* descargado de Hugging Face. **Sin BYOK y sin nube** |
| Idiomas | Inglés primero. Los comandos comunes también funcionan en ES/DE/FR/PT/IT |
| Privacidad | Local por defecto, funciona offline después de la instalación y no requiere cuenta |
| Debilidades | Instalador sin firmar, sin auditoría, acciones limitadas, sin memoria, sin proactividad y sin integraciones |

**Lectura:** Nixi gana en pulido, foco y en ser local de verdad. No tiene memoria, ni ecosistema, ni BYOK, ni automatizaciones. En todo eso Koko ya tiene ventaja de partida.

### 1.2 Qué tenemos en KokoAssistant

**Activos que se pueden reaprovechar**
- **Tauri 2 + React 18 + Vite** (`src-tauri/`, `ui/`). La ventana es transparente, sin marco y siempre encima, con icono en la bandeja y atajo global. Es la base ideal para una notch.
- Pipeline de voz (`pipeline/continuous_voice.py`): VAD por energía, STT con faster-whisper local o Groq, y TTS con Edge, Kokoro ONNX o pyttsx3.
- Router de IA BYOK (`providers/ai_router.py`) con varios proveedores y búsqueda web previa.
- Unas 20 herramientas (`tools/registry.py`) y un sistema de extensiones, macros, sesiones, perfiles, permisos y log de auditoría.
- Detector de juegos con modos GAMING y QUALITY. Ningún competidor lo tiene.

**Deuda que bloquea**
1. **Seguridad crítica.** El daemon en `127.0.0.1:8765` responde con `Access-Control-Allow-Origin: *` y no pide autenticación (`service/ipc_server.py:144,274`). Llega a `system_action`, que ejecuta comandos en la terminal, así que cualquier web abierta en el navegador podría mandarle órdenes. Además, `voice_auth` aprueba solo las acciones de riesgo y el sistema de archivos tiene por defecto `scope: extended`.
2. **No hay LLM local.** Offline solo funcionan el STT, el TTS y el parser de intents por regex (`nlu/intent_parser.py`, unas 2300 líneas).
3. **Las integraciones con el ecosistema son falsas.** `extensions/koko_environment.py` y `tools/koko_account.py` devuelven datos inventados, como una URL de AirMe ficticia o estadísticas de KokoMusic que no existen.
4. **Empaquetado.** El exe depende del `.venv` del repo y para compilar hacen falta Rust, Node y Python. No hay instalador autónomo.
5. **Monolitos:** `orchestrator.py` (unas 1400 líneas), `ipc_server.py` (un parser HTTP escrito a mano), `QuickQueryModal.tsx` (unas 3000 líneas). A eso se suman dependencias que faltan en `requirements.txt` (faster-whisper, kokoro-onnx, opencv…) y una que sobra (`pipecat-ai`).
6. Los modelos están fijados en el código y algunos ya son obsoletos (`llama3-70b-8192`, `gemini-1.5-flash`).
7. Wake word por transcripción continua. Cuesta mucha CPU y da falsos positivos. El modelo openWakeWord por defecto es "alexa".

### 1.3 Ecosistema (repos hermanos)

| App | Dónde vive | Superficie para integrar | Autenticación | Dificultad |
|---|---|---|---|---|
| **KokoMusic** | `../KokoMusic` (Express :3001, Electron, Android, HF Space y Render) | REST `/api/*`. Lo más útil es `POST /api/playback/command` (`play_track`, `next`, `seek`, `add_to_queue`…) y `GET /api/playback/state` | Cuentas propias. Identifica al usuario **solo con la cabecera `x-user-id`, sin comprobar ningún token** | Fácil, pero hay que arreglar la autenticación |
| **AirMe** | Dentro de `../KokoPortfolio` (`src/pages/api/airme/**`, spec en `docs/airme-api.md`) | `POST /items` (texto o archivo con subida firmada), `GET /items?since=`, emparejamiento por QR o código | `Bearer deviceToken`, y en v2 se vincula a la Koko Account | Fácil |
| **KMovie** | `../KMovies` (Python stdlib :8000 y Render) | `/api/buscar`, `/api/titles/<id>.json`, `/api/play/<id>` | Token de Supabase más una allowlist | Media. **Riesgo legal** por las fuentes que agrega |
| **KOutfit** | `../KOutfit` (React y Supabase directo) | RPCs de Supabase `kcloths.buscar`, `facetas`, más el generador determinista `web/src/outfit.js` | Sesión de Supabase con RLS | Media (no tiene REST propio) |
| **KokoAI** | Dentro de `../KokoPortfolio` (`/api/chat`, `public/kokoai/skills/*.md`) | Chat multiproveedor (Groq, Gemini, OpenRouter…) con balanceador de carga y skills en Markdown con frontmatter | Portfolio | Fácil |

Todas las apps comparten **un único proyecto de Supabase**, que es la base natural de una **Koko Account**. KokoMusic es la excepción.

---

## 2. Decisiones de arquitectura

### 2.1 ¿Cambio de stack? → **Híbrido: Tauri/Rust para el "cuerpo" y Python para el "cerebro"**

| Opción | Pros | Contras | Veredicto |
|---|---|---|---|
| A. Mantener Tauri y el daemon Python, empaquetando Python como *sidecar* | Reaprovecha el 80 % y todo el ecosistema de ML (faster-whisper, llama-cpp, onnx) | Instalador más pesado (unos 150 MB sin modelos) | ✅ **Elegida** |
| B. Reescribir todo en Rust (whisper-rs, llama.cpp bindings, ort) | Un único binario, arranque instantáneo, menos RAM | Hay que reescribir unas 20 000 líneas. Iterar sobre la parte de IA es más lento | Solo para piezas concretas |
| C. Electron y Node | Igual que KokoMusic | Más pesado que Tauri. Pierde el trabajo hecho | ❌ |

**Reparto concreto:**
- **Rust (src-tauri):** ventana notch, atajos globales (Alt Derecho mantenido), **inyección de texto** (SendInput y portapapeles), lectura de la sesión multimedia de Windows (GSMTC) para la tarjeta de música, Shelf de arrastrar y soltar, bandeja, actualizador y gestión del ciclo de vida del sidecar.
- **Python (daemon "koko-core"):** audio, VAD, STT, wake word, LLM local, router, herramientas, memoria y conectores.
- **Comunicación:** se sustituye el HTTP escrito a mano por **FastAPI y WebSocket** en `127.0.0.1`, con un **token por sesión** que Tauri genera al lanzar el sidecar y pasa por stdin o una variable de entorno. Se acepta el origen `tauri://localhost` y se rechaza cualquier otro.
- **Empaquetado:** Python embebido (python-build-standalone o PyInstaller en modo onedir) como `externalBin` de Tauri. Los modelos se descargan la primera vez, igual que en Nixi.

### 2.2 Capa base local y offline (el "suelo" de calidad)

Principio: **todo lo que Nixi hace offline, Koko también lo hace offline.** BYOK solo **mejora** la calidad. Nunca es requisito.

| Pieza | Propuesta | Notas |
|---|---|---|
| VAD | **Silero VAD** (ONNX) | Sustituye al VAD por energía RMS |
| Wake word | **openWakeWord** con un modelo propio *"Oye Koko"* entrenado con TTS sintético | Coste de CPU casi nulo. Se deja de transcribir en continuo |
| STT | **faster-whisper** (`small` int8 en CPU, `large-v3-turbo` con GPU) o whisper.cpp | Detecta el idioma automáticamente. Usa el diccionario personal como `initial_prompt` |
| LLM local | **llama.cpp** (`llama-server`, compatible con la API de OpenAI) con GGUF Q4 | Perfiles **Small** (de 1,5 a 2 B, unos 1,5 GB) y **Standard** (de 4 a 8 B, de 3 a 5 GB). Se elige el modelo concreto con la evaluación de la fase 2 (familias Qwen, Gemma, Llama, con licencia permisiva) |
| Function calling local | Salida JSON **restringida con gramática GBNF** a partir del esquema de las herramientas | Esto es lo que hace fiable a un modelo de 3 B como agente |
| NLU rápido | Se conserva el **parser de regex** como "vía rápida" (menos de 50 ms) para comandos cerrados. Si no hay coincidencia segura, decide el LLM local | Hay que dividir `intent_parser.py` por dominios |
| TTS | **Piper** (voces es_ES y es_MX de calidad, muy ligero) y Kokoro ONNX. Edge TTS solo si hay conexión | Kokoro tiene poco español |
| Embeddings y memoria | **SQLite + sqlite-vec** con un modelo de embeddings multilingüe pequeño (ONNX) | Todo local |
| Visión de pantalla (opcional) | OCR de Windows (`Windows.Media.Ocr`, gratis y local) y un VLM pequeño opcional | Por defecto basta con el OCR y el árbol de accesibilidad (UIA) |

**Perfiles de hardware** (se detectan en el onboarding):
- *Lite* (8 GB, sin GPU): Whisper small, LLM Small y Piper.
- *Standard* (16 GB): Whisper small o medium y LLM Standard.
- *Power* (GPU con 6 GB o más de VRAM): Whisper large-v3-turbo y LLM Standard en GPU.
- *Gaming*: se reutiliza `game_detector`. El LLM se descarga de la GPU y pasa a la nube si hay BYOK, o al modo Lite si no.

### 2.3 Router de IA: local primero, escalado opcional

```
entrada → [vía rápida regex] → herramienta directa
       ↘ [LLM local + gramática] → herramienta / respuesta
          ↘ (si complejidad alta Y el usuario lo permite) → BYOK (Claude / OpenAI / Gemini / Groq…)
          ↘ (si no hay BYOK) → "Koko Cloud" vía KokoAI /api/chat (gratis, con límites)
```
- Un único cliente compatible con la API de OpenAI (`llama-server` también lo es), con adaptadores para Anthropic y Gemini.
- Los modelos van **en la configuración, no en el código**, con un catálogo remoto que se pueda actualizar.
- Política visible para el usuario: *"Solo local"*, *"Local + preguntar antes de usar la nube"* o *"Automático"*.
- **KokoAI como nivel gratuito en la nube:** ya tiene un balanceador sobre proveedores gratuitos. Da un "modo nube" sin pedir claves al usuario. Esto lo diferencia de Nixi.

### 2.4 Herramientas → contrato único y compatible con MCP

- Cada herramienta declara `name`, `description`, `input_schema` (JSON Schema), `risk` (`safe`, `confirm` o `dangerous`) y `offline: bool`.
- El mismo esquema alimenta la gramática GBNF del LLM local, el *tool use* de Claude y OpenAI y un futuro **servidor MCP** que expone Koko a otros clientes.
- **Cliente MCP** en Koko, para que el usuario conecte sus propios servidores MCP. Nixi no lo tiene.
- Las acciones `dangerous` (ejecutar comandos, borrar, apagar, enviar mensajes) **siempre** se confirman en la notch.

---

## 3. Experiencia de usuario: la "Koko Island" con personaje

### 3.1 Concepto: Dynamic Island y Koko dentro
- Una isla **enganchada al borde superior** de la pantalla, no flotando. El borde de arriba es recto y está pegado al límite de la pantalla. Las esquinas superiores son **cóncavas**, como "hombros" que se funden con el borde, y solo las de abajo son redondeadas. Visualmente parece que la isla "cuelga" del borde, como una gota.
- **Fondo:** degradado [Gradient ASCII](https://reactbits.dev/backgrounds/gradient-ascii) recortado con la forma de la isla, en tonos oscuros (violetas y azules de Koko sobre negro).
- Se transforma con animaciones elásticas entre tres tamaños:
  - **Compacta** (unos 180×32 px): el personaje, más un indicador a la derecha (forma de onda, cuenta atrás o carátula).
  - **Media** (unos 360×64 px): actividad en vivo. Por ejemplo, la música que suena, un temporizador o un envío de AirMe con su progreso.
  - **Expandida** (unos 420×280 px o más): la respuesta, la confirmación de una acción de riesgo o la tarjeta de una app.
- **Actividades en paralelo:** si hay dos a la vez (música y temporizador), la isla se divide en una píldora principal y una burbuja satélite, como en iOS.
- Se oculta sola en pantalla completa y en **modo gaming** (se reutiliza `game_detector`).
- Se puede mover entre monitores y tiene un modo "mínimo" que deja solo los ojos del personaje.

### 3.2 El personaje "Koko": un tucán
- La mascota es un **tucán** que vive dentro de la isla: cuerpo negro, babero blanco, anillo azul alrededor del ojo y **un pico grande naranja y amarillo**. Destaca muy bien sobre el fondo ASCII oscuro y se reconoce incluso a 24 px.
- **El pico es lo que más expresa:** se abre para hablar (sincronizado con la amplitud del TTS), se entreabre al escuchar, se inclina al dudar y se esconde bajo el ala al dormir.
- Accesorios por app: auriculares (KokoMusic), palomitas (KMovie), pajarita o percha (KOutfit) y avión de papel (AirMe). El tucán también puede "llevar" el sobre de AirMe en el pico.
- **Cada estado del asistente es una expresión:**

| Estado | Personaje | Isla |
|---|---|---|
| En reposo | Parpadea y de vez en cuando se acicala | Compacta |
| Wake word detectado | Levanta la cabeza y da un saltito | Se ensancha |
| Escuchando | Pico entreabierto y cabeza ladeada hacia ti | Voice Pill |
| Dictando | Mira hacia abajo, como si "escribiera" con el pico | Voice Pill y transcripción parcial |
| Pensando | Mira hacia arriba | Thought Line |
| Hablando | El pico se abre al ritmo del TTS | Text Type con subtítulo |
| Acción hecha | Guiño y saltito | Status Mark ✓ y se contrae |
| Error o "no te entendí" | Inclina la cabeza y el pico | Pide que lo repitas |
| Acción peligrosa | Postura seria y erguida | Expandida con Confirmar y Cancelar |
| Gaming / No molestar | Pico bajo el ala, "zzz" | Mínima u oculta |
| Música (KokoMusic) | Mueve la cabeza al ritmo, con auriculares | Elastic Slider y controles |
| Proactivo (briefing) | Aletea para saludar | Tarjeta con resumen |

- **Tecnología: [Rive](https://rive.app)**, que tiene un runtime para web y React con *state machines*. Las entradas de la máquina de estados (`state`, `audioLevel`, `mood`, `lookAt`) se alimentan desde el bus de eventos del daemon. Consume muy poca CPU y GPU, el archivo `.riv` ocupa unas decenas de KB, y se puede iterar el arte sin tocar código. Si Rive no encaja, la alternativa es Lottie, o SVG con Framer Motion para un primer prototipo.
- **Personalización:** apariencias (skins) y colores de acento. Más adelante, cada app del ecosistema puede "vestir" al personaje: auriculares en KokoMusic, palomitas en KMovie, percha en KOutfit, un avión de papel en AirMe. Así refuerza la marca común de Koko.
- **Accesibilidad:** opción de reducir el movimiento, alto contraste y avisos para el lector de pantalla en cada cambio de estado. El personaje se puede desactivar y dejar una isla sobria.
- **Rendimiento:** pausar la animación cuando la isla está oculta o en modo gaming. Objetivo: menos del 1 % de CPU en reposo.

### 3.3 Implementación técnica de la isla
- Ventana de Tauri propia (`island`): transparente, sin marco, siempre encima, sin barra de tareas, en `y = 0` y centrada en el monitor activo. **Deja pasar los clics** fuera de la forma visible (`set_ignore_cursor_events` con zonas activas). Se ajusta al DPI.
- **Forma enganchada:** un único `path` SVG generado a partir de `(ancho, alto, radio inferior, radio de hombro)`. Los hombros son dos arcos cóncavos de unos 10–14 px en las esquinas superiores. Se usa como `clip-path: path(...)` del contenedor, y el ancho y el alto se animan con un *spring* (Motion). El path se recalcula en cada frame para que la forma "se estire" sin deformar los hombros.
- **Capas, de abajo arriba:** Gradient ASCII (canvas WebGL2) → velo oscuro para dar contraste → contenido (personaje y componentes) → borde interior de 0,5 px muy sutil.
- El personaje se dibuja en un `<canvas>` de Rive dentro de la isla.

### 3.4 Sistema de componentes (React Bits)
Instalación con el registro shadcn: `npx shadcn@latest add @react-bits/<Nombre>-TS-TW`. Las variantes TypeScript + Tailwind encajan con el `ui/` actual (React, Vite y TS). Las dependencias que se añaden son `motion` y `@hugeicons/react`.

| Uso en la isla | Componente | Configuración / adaptación |
|---|---|---|
| Fondo de la isla | [Gradient ASCII](https://reactbits.dev/backgrounds/gradient-ascii) | **Color vivo de la portada del álbum que suena** (ver más abajo). Si no suena nada, paleta Koko. Además: `shape="horizon"`, `cellSize` 10–12, `grain` bajo, `mouseInteraction` solo en modo expandido, `intro` al aparecer. **Rendimiento:** `dpr` 1, se pausa en compacta, oculta y gaming, y en compacta se cambia por un degradado CSS estático |
| Voz (escuchar y dictar) | [Voice Pill](https://reactbits.dev/micro/voice-pill) | `mode="hold"` asociado a Alt Derecho y `slideToCancel`. **Adaptación:** el audio lo captura el daemon Python y no el navegador, así que se *forkea* para aceptar una prop `level` externa (por WebSocket) en vez de `reactive="mic"`. Así no se pide el micrófono dos veces |
| Pensar | [Thought Line](https://reactbits.dev/micro/thought-line) | `steps` = las llamadas a herramientas del router (por ejemplo "Buscando en KokoMusic…"). `doneLabel` "Pensado en", `collapseOnSettle`. Su `onSettle` dispara la contracción de la isla |
| Música | [Elastic Slider](https://reactbits.dev/components/elastic-slider) | Dos usos: la **barra de progreso** de la canción (con `onChangeEnd` hace `seek` en KokoMusic) y el **volumen**, con `wheel` activo y los iconos por defecto. `thickness` 4 y `activeThickness` 8 para que quepa en la isla |
| Respuestas en streaming | [Text Type](https://reactbits.dev/text-animations/text-type) | Muestra los tokens a medida que llegan |
| Llamadas a herramientas | [Call Chip](https://reactbits.dev/micro/call-chip) | Una pastilla por herramienta, que acaba en verde o rojo |
| Acción hecha o en curso | [Status Mark](https://reactbits.dev/micro/status-mark) | Pasa de anillo a arco de progreso y a ✓. Sirve para envíos de AirMe y descargas de modelos |
| Temporizadores | [Counter](https://reactbits.dev/components/counter) | Dígitos que ruedan, como un cuentakilómetros |
| Etiquetas secundarias | [Shiny Text](https://reactbits.dev/text-animations/shiny-text) | Solo en un elemento a la vez, para no recargar |

**Fondo dinámico según la portada:**
- Cuando hay música (KokoMusic o cualquier reproductor vía GSMTC, que también da la miniatura), se extrae el **color vibrante dominante** de la carátula. En el frontend se usa [node-vibrant](https://github.com/Vibrant-Colors/node-vibrant) (los *swatches* `Vibrant`, `DarkVibrant` y `LightVibrant`), o un k-means propio en un canvas de 64×64.
- **Se fuerza a que sea vivo:** en el espacio OKLCH se sube el croma a ≥ 0,15 y la luminosidad se deja entre 0,55 y 0,75. Así, una portada gris o apagada también produce un color con vida, y los textos blancos siguen siendo legibles sobre el velo oscuro.
- Se construye una paleta de 4 colores para la prop `colors` de Gradient ASCII: `[DarkVibrant, Vibrant, LightVibrant, Vibrant con el tono rotado unos 20°]`.
- **Transición de unos 800 ms** entre canciones, interpolando en OKLCH para que no aparezcan tonos grises intermedios. El acento de la UI (relleno del Elastic Slider, barras de la Voice Pill) usa el mismo color.
- La paleta se guarda en caché por `albumId` y se calcula fuera del hilo principal (Web Worker con `OffscreenCanvas`).
- **Ajuste en Isla y apariencia → "Color del fondo":** *Portada del álbum* (por defecto), *Koko* (violeta fijo) o *Personalizado*.

**Reglas de diseño limpio:** una sola animación protagonista por estado, tipografía Inter o Geist a 13 y 15 px, solo dos pesos y un color de acento (el violeta de Koko). Todo lo demás en grises sobre el fondo ASCII oscuro.

### 3.5 Modos e interacción

- Las animaciones de la isla siguen los estados de la tabla del apartado 3.2.
- **Tres modos, como en Nixi, más uno:**
  1. **Dictar** (mantener Alt Derecho): transcribe y escribe en la app que tiene el foco. Variantes *Clean* (reglas y puntuación) y *Polished* (pasa por el LLM local).
  2. **Comando** ("Oye Koko" o Alt Derecho + Mayús): ejecuta herramientas.
  3. **Escribir** (atajo + instrucción): genera un borrador en el campo activo, usando la selección y el portapapeles como contexto.
  4. **Preguntar** (nuevo): una conversación con memoria que muestra la respuesta en una tarjeta expandida. Sustituye al `QuickQueryModal` actual.
- **Tarjetas en vivo:** música (GSMTC más KokoMusic), temporizadores y recordatorios, la **Shelf conectada a AirMe** (un archivo soltado se puede enviar al móvil) y notificaciones del ecosistema.
- **Onboarding en 4 pasos:** micrófono → perfil de hardware y descarga de modelos con barra de progreso → atajos → (opcional) Koko Account y claves BYOK.
- Hay que trocear `QuickQueryModal.tsx` en componentes (`Island`, `Cards/*`, `Settings/*`) y preparar un *design system* mínimo con tokens compartidos, que luego se pueda reutilizar en las demás apps Koko.

### 3.6 Ajustes

Hay dos niveles: **ajustes rápidos dentro de la isla** y una **ventana de ajustes completa**.

**Cómo se abren:**
- Con **clic derecho en la isla**, o pasando el cursor por encima y pulsando el engranaje que aparece a la derecha: se despliegan los ajustes rápidos.
- Desde "Todos los ajustes" en los ajustes rápidos, el menú de la bandeja, el atajo `Ctrl + Alt + ,` o por voz ("Oye Koko, abre los ajustes"): se abre la ventana completa.

**Ajustes rápidos (la isla expandida, unos 380×200 px):**
- Interruptores en una fila: micrófono silenciado, no molestar, modo gaming forzado y "solo local" (sin nube).
- Selector de modo de IA: Local, Auto o Nube.
- Elastic Slider para el volumen de la voz de Koko.
- Un enlace a "Todos los ajustes".

**Ventana completa** (ventana de Tauri de unos 860×600 px, con barra lateral, fondo oscuro y una franja de Gradient ASCII muy tenue en la cabecera, con el tucán):

| Sección | Contenido |
|---|---|
| **General** | Iniciar con Windows, idioma de la interfaz y de la voz, atajos (Dictar, Comando, Escribir, Preguntar y Ajustes) con editor de combinaciones, comportamiento en pantalla completa |
| **Voz** | Micrófono y prueba de nivel, wake word ("Oye Koko") con su sensibilidad, modelo STT, voz TTS con vista previa, velocidad, dictado *Clean* o *Polished*, diccionario personal |
| **IA y modelos** | Política (Solo local, Preguntar antes de usar la nube o Auto), perfil de hardware (Lite, Standard o Power), modelos descargados con su tamaño (descargar, borrar o cambiar), claves BYOK guardadas en el Credential Manager con un botón "Probar", Koko Cloud (KokoAI) activado o desactivado |
| **Isla y apariencia** | Monitor, ancho máximo, ocultar en pantalla completa, fondo Gradient ASCII (activado, intensidad, y color del fondo: portada del álbum, Koko o personalizado), tucán (activado, skin, accesorios por app), reducir movimiento, alto contraste |
| **Cuenta** | Koko Account (iniciar o cerrar sesión, perfil), dispositivos vinculados (AirMe, móvil), sincronización de ajustes entre equipos |
| **Plugins** | Cuatro pestañas: **Conectores**, **Extensiones**, **Skills** y **MCP**, más un **catálogo** para descubrir e instalar. El detalle está en el apartado 3.7 |
| **Herramientas y permisos** | Lista de todas las herramientas (las integradas y las de los plugins) con su nivel de riesgo y la opción de pedir confirmación siempre, preguntar o permitir. Carpetas permitidas para `file_ops`. **Las acciones peligrosas no se pueden poner en "permitir siempre"** |
| **Memoria y privacidad** | Ver, editar y borrar los recuerdos, historial y cuánto se guarda, exportar o borrar todos los datos, prueba offline, telemetría (desactivada por defecto), registro de auditoría |
| **Automatizaciones** | Macros y rutinas (por ejemplo, el briefing matutino) con disparadores y acciones |
| **Acerca de** | Versión, buscar actualizaciones (Tauri Updater), canal estable o beta, diagnóstico exportable y licencias de los modelos |

**Notas técnicas:**
- Una única fuente de verdad: el `config.yaml` validado con pydantic en el daemon. La UI lee y escribe mediante `settings.get` y `settings.patch` por WebSocket, y el daemon emite `settings.changed` para que la isla y la ventana se sincronicen. Hay que quitar las reescrituras directas del yaml que hace hoy `ipc_server.py`.
- Los secretos (claves BYOK y tokens de la Koko Account) **nunca** se guardan en el yaml: van al Credential Manager y la UI solo ve `••••1234`.
- Los cambios se aplican en el momento, sin botón Guardar. Los que necesitan reiniciar el daemon (por ejemplo, cambiar de modelo) muestran un aviso con un botón "Reiniciar ahora".
- Se migra el contenido de `SettingsPanel.tsx` y de `ExtensionsDrawer.tsx` a estas secciones.

### 3.7 Plugins: conectores, extensiones, skills y MCP

**Tipos de plugin:**

| Tipo | Qué es | Ejemplos | Cómo se ejecuta |
|---|---|---|---|
| **Conector** | Se conecta a un servicio con cuenta (OAuth, clave de API o Koko Account) y aporta herramientas y datos | KokoMusic, AirMe, KOutfit, KMovie, KokoAI · Spotify, Google Calendar, Gmail, Notion, Home Assistant | Proceso aparte (servidor MCP por stdio) |
| **Extensión** | Funcionalidad local que no necesita cuenta. Puede aportar herramientas, tarjetas para la isla o disparadores | Traductor, finanzas, descargador de medios, mapas, webhooks, tiempo | Proceso aparte (MCP) o módulo Python *in-process* solo si es de confianza (integradas) |
| **Skill** | Instrucciones y prompts en Markdown con frontmatter, **el mismo formato que KokoAI** (`public/kokoai/skills/*.md`). No contiene código | Calculadora, traductor, "modo código", "kokomo" | Se inyecta en el prompt del router cuando aplica |
| **Servidor MCP** | Cualquier servidor MCP de terceros que añada el usuario (comando local o URL) | Filesystem, GitHub, bases de datos | Cliente MCP de Koko (stdio o HTTP) |

**Arquitectura: todo plugin con código es, por dentro, un servidor MCP.**
- Un único mecanismo para descubrir herramientas, aislar procesos y gestionar permisos. Los conectores del ecosistema Koko se publican igual (`koko-plugin-kokomusic`…) y además los podrían usar Claude Desktop u otros clientes.
- **Manifiesto `koko-plugin.json`:** `id`, `nombre`, `tipo`, `versión`, `autor`, `icono`, `entrypoint` (comando MCP o URL), `auth` (`none`, `api_key`, `oauth`, `koko_account`), **`permissions`** (red y dominios, archivos, micrófono, pantalla, portapapeles, notificaciones), `settings_schema` (JSON Schema con el que la UI genera el formulario de ajustes del plugin automáticamente), `tools_risk` (nivel de riesgo por herramienta), `island_cards` (tarjetas que puede mostrar) y `offline: bool`.
- Se migra `extensions/manager.py` y `~/.koko/extensions.json` a este modelo. Las extensiones actuales se convierten en plugins integrados.

**UI (Ajustes → Plugins):**
- **Pestaña Instalados**, filtrable por tipo. Cada plugin aparece como una fila con icono, nombre, estado (Conectado, Requiere iniciar sesión, Error, Actualización disponible), un interruptor para activarlo y un menú (Ajustes, Permisos, Actualizar, Desinstalar).
- **Detalle del plugin:** descripción, herramientas que aporta (con su nivel de riesgo y su política de confirmación), permisos concedidos y revocables, formulario generado a partir de `settings_schema`, cuenta conectada y registro de uso.
- **Catálogo:** con búsqueda y categorías (Ecosistema Koko, Productividad, Música y ocio, Hogar, Desarrollo). Las insignias indican *Oficial Koko*, *Verificado* o *Comunidad*. Al instalar aparece una **pantalla de consentimiento** que lista los permisos que pide el plugin, como hacen los navegadores.
- **Añadir manualmente:** un servidor MCP (comando o URL), una skill (archivo `.md`) o una carpeta local en modo desarrollador.
- **Desde la isla:** si el usuario pide algo que solo un plugin no instalado sabe hacer, por ejemplo "pon la calefacción a 21 grados", Koko sugiere "Instalar Home Assistant" en la isla expandida.

**Seguridad:**
- Los plugins de terceros se ejecutan **fuera del proceso** del daemon, sin acceso a sus secretos. Sus tokens se guardan en el Credential Manager con un espacio de nombres propio para cada plugin.
- Se comprueban los permisos declarados en el manifiesto: las herramientas `dangerous` de cualquier plugin pasan siempre por la confirmación de la isla.
- Los plugins del catálogo van firmados con un hash y una firma del registro, y se actualizan con la aprobación del usuario si cambian los permisos.
- **Sincronización de skills con KokoAI** por la Koko Account (`/api/skills`).

**Encaje en la hoja de ruta:** el modelo de plugins y el cliente MCP pasan a la **fase 1** (son la base de las herramientas). Los conectores Koko se hacen en la **fase 4**. El catálogo y la firma se hacen en las **fases 5 y 6**.

---

## 4. Integración con el ecosistema

### 4.1 Requisitos previos (en los otros repos)
1. **Koko Account unificada** con el Supabase compartido. KokoAssistant inicia sesión con **OAuth PKCE y un deep link `koko://auth`** registrado por Tauri, y guarda el refresh token en el **Windows Credential Manager** (crate `keyring`).
2. **KokoMusic:** validar un JWT de Supabase en lugar de fiarse de `x-user-id`. Es un cambio necesario, porque hoy cualquiera puede suplantar a otro usuario.
3. **Contrato de API por app** (`docs/assistant-contract.md` en cada repo): endpoints, esquemas y errores. Así se evita depender de detalles internos.
4. (Fase posterior) Cada app publica su propio **servidor MCP**. Koko lo consume y Claude Desktop también podría hacerlo.

### 4.2 Conectores (en `src/koko/connectors/`, sustituyen a los mocks)

| Conector | Herramientas para el asistente | Endpoint |
|---|---|---|
| `kokomusic` | `music.play(query)`, `music.control(next/prev/pause/seek)`, `music.queue_add`, `music.recommend(mood)`, `music.identify()` (Shazam con el micrófono) | `/api/search` → `/api/playback/command` sobre el dispositivo activo |
| `airme` | `airme.send(text\|file\|clipboard\|screenshot, to=device)`, `airme.inbox()` | `POST /api/airme/items`, `GET /items?since=` |
| `kmovie` | `movies.search`, `movies.recommend(genre, mood)`, `movies.open(id)` | `/api/buscar`, `/api/titles/<id>.json`. Abre la PWA, nunca reproduce directamente |
| `koutfit` | `outfit.suggest(occasion, weather)`, `outfit.find(product)` | RPC `kcloths.buscar`, y `outfit.js` portado a Python o ejecutado en un worker JS |
| `kokoai` | `kokoai.ask` (nivel de nube gratuito) y **sincronización de skills** (mismo formato Markdown con frontmatter) | `/api/chat`, `/api/skills` |

**Ejemplos de flujos entre apps** (el valor diferencial):
- *"Oye Koko, ¿qué me pongo hoy?"* → `get_weather` + `outfit.suggest`, y la tarjeta enlaza a KOutfit.
- *"Pon algo para concentrarme y mándame al móvil el PDF que tengo abierto"* → KokoMusic + AirMe.
- *"Recomiéndame una peli como la de anoche y pon su banda sonora"* → KMovie + KokoMusic (ya existe un contrato entre ambas en `KMovies/CONTRATO-kokomusic.md`).

---

## 5. Hoja de ruta por fases

> Las estimaciones son para una persona a tiempo parcial con ayuda de Claude Code. Cada fase se puede entregar por separado.

### Fase 0 — Seguridad y saneamiento (1–2 semanas) 🔴 *bloqueante*
- [x] Token de sesión en el daemon (`service/ipc_auth.py`, `~/.koko/ipc_token`). Quitar `Access-Control-Allow-Origin: *`, comprobar el `Origin` y el `Host`.
- [x] Confirmación obligatoria para comandos, cerrar apps, borrar o mover, `shutdown`, `git push`, `whatsapp` y `email` (`security/confirmation.py`). La acción queda pendiente y se confirma en la isla con `confirm_action`; en la CLI se pregunta en la terminal. `scope` por defecto `restricted`, con las carpetas del usuario.
- [x] Sustituir los mocks de `koko_environment.py` y `koko_account.py` por un mensaje claro de *"no conectado"*.
- [x] Dependencias: quitado `pipecat-ai`; extras `local` y `extras` en `pyproject.toml` y `requirements-optional.txt`.
- [x] Archivos sueltos de la raíz movidos a `scripts/dev/` y `tests/fixtures/`. `PyWhatKit_DB.txt` (con datos personales) sacado de git e ignorado.
- [x] IDs de modelos en `config.yaml → models:` (`ModelsConfig` + `koko.providers.models.models()`), sin cambiar los valores actuales.
- **Hecho cuando:** una página web cualquiera no puede invocar al daemon, y los tests pasan.

### Fase 1 — Núcleo nuevo y empaquetado (3–4 semanas)
- [ ] Daemon con **FastAPI y WebSocket**, y un bus de eventos (`state`, `partial_transcript`, `tool_call`, `card`).
- [ ] Registro de herramientas con JSON Schema y niveles de riesgo. Migrar las herramientas actuales.
- [ ] **Sistema de plugins** (apartado 3.7): manifiesto `koko-plugin.json`, cliente MCP y ciclo de vida de los procesos. Migrar `extensions/manager.py`.
- [ ] Partir `orchestrator.py` en `pipeline/{dictate,command,write,ask}.py` y `intent_parser.py` por dominios.
- [ ] Python embebido como sidecar de Tauri, más un **gestor de modelos** (descarga, verificación SHA-256, reanudación).
- [ ] CI en GitHub Actions: tests, build de Tauri y artefacto MSI/NSIS.
- **Hecho cuando:** se instala en un Windows limpio sin Python ni Node.

### Fase 2 — Capa offline (4–6 semanas)
- [ ] Silero VAD, el wake word *"Oye Koko"* (openWakeWord), STT local optimizado y Piper.
- [ ] `llama-server` como sidecar, perfiles Small y Standard, y **function calling con GBNF**.
- [ ] Router de tres niveles (regex → local → BYOK o Koko Cloud) con política visible.
- [ ] **Conjunto de evaluación:** unas 300 frases en ES y EN etiquetadas con su intent y argumentos, y medidas de latencia. Sirve para elegir el modelo local y para detectar regresiones.
- **Hecho cuando:** con la red desactivada, el 90 % o más de los comandos del conjunto aciertan herramienta y argumentos, y la latencia de voz a acción es menor de 1,5 s (p50) en el perfil Standard.

### Fase 3 — Koko Notch y los modos (3–4 semanas)
- [ ] Ventana notch en Tauri, animaciones y tarjetas.
- [ ] **Dictar** con Alt Derecho e inyección nativa de texto desde Rust. Modos Clean y Polished y diccionario personal.
- [ ] **Escribir** con contexto de la selección y del portapapeles. **Preguntar** con historial.
- [ ] Tarjeta de música (GSMTC), Shelf y onboarding.
- **Hecho cuando:** el dictado funciona en Word, Outlook, VS Code, Chrome y Discord sin perder caracteres.

### Fase 4 — Ecosistema (3–5 semanas, en paralelo con trabajo en los otros repos)
- [ ] Koko Account con OAuth PKCE, deep link y keyring.
- [ ] Autenticación JWT en KokoMusic (repo KokoMusic).
- [ ] Conectores `kokomusic` → `airme` → `koutfit` → `kmovie` → `kokoai`, en ese orden de valor y facilidad.
- [ ] Shelf conectada a AirMe y notificaciones de AirMe en la notch.
- **Hecho cuando:** los tres flujos entre apps de la sección 4.2 funcionan de principio a fin.

### Fase 5 — Ir más allá de Nixi (continuo)
- [ ] **Memoria a largo plazo** local (SQLite y sqlite-vec): hechos del usuario, preferencias y resúmenes de sesión. Con un panel para verla y borrarla.
- [ ] **Proactividad** opcional: briefing matutino (tiempo, calendario, outfit, música) y avisos según el contexto.
- [ ] **Contexto de pantalla:** OCR de Windows y UIA, y un VLM opcional para "¿qué es esto?".
- [ ] **Automatizaciones** (evolución de las macros): disparadores por hora, app o evento del ecosistema, más acciones.
- [ ] **Cliente MCP** para servidores del usuario, y **servidor MCP** que expone Koko.
- [ ] Skills compartidas con KokoAI.

### Fase 6 — Distribución y confianza (en paralelo desde la fase 1)
- [ ] **Instalador firmado** (Authenticode, por ejemplo con Azure Trusted Signing) y Tauri Updater con firmas. Nixi no tiene esto.
- [ ] Página de privacidad con el detalle exacto de qué sale a la red y cuándo, y una "prueba offline" reproducible.
- [ ] Telemetría solo si el usuario la activa y diagnósticos exportables a mano.

---

## 6. Matriz de paridad y diferenciación

| Capacidad | Nixi | Koko hoy | Koko 2.0 |
|---|---|---|---|
| Dictado local en cualquier app | ✅ | ❌ | ✅ (F3) |
| Comandos por voz offline | ✅ (cerrados) | 🟡 (regex; el resto necesita nube) | ✅ regex + LLM local (F2) |
| Wake word eficiente | ✅ | 🟡 (transcripción continua) | ✅ (F2) |
| LLM local | ✅ | ❌ | ✅ (F2) |
| BYOK / nube | ❌ | ✅ | ✅ + nivel gratuito Koko Cloud |
| Memoria | ❌ | 🟡 (un archivo de texto) | ✅ vectorial local (F5) |
| Integraciones propias | ❌ | ❌ (mocks) | ✅ 5 apps (F4) |
| MCP | ❌ | ❌ | ✅ cliente y servidor (F5) |
| Modo gaming | ❌ | ✅ | ✅ |
| Español como idioma principal | 🟡 | ✅ | ✅ |
| Instalador firmado y actualizador | ❌ | ❌ | ✅ (F6) |

---

## 7. Riesgos y preguntas abiertas

1. **KMovie** agrega fuentes de terceros con una situación legal poco clara. Propuesta: el asistente solo **busca y abre la PWA**, nunca devuelve enlaces de reproducción, y la integración se puede desactivar.
2. **Calidad del LLM local en español con tool calling:** se mitiga con GBNF, la vía rápida de regex y la evaluación de la fase 2 antes de elegir modelo.
3. **Tamaño de la descarga:** el instalador pesa unos 150 MB y los modelos se descargan aparte, entre 2 y 6 GB según el perfil.
4. **Repo de AirMe:** `KokoPortfolio/.claude/launch.json` apunta a `../AirMe`, que no existe. Hay que confirmar si AirMe vive solo en KokoPortfolio.
5. **Solo Windows:** la notch, GSMTC, SendInput y UIA son nativos. Si se quiere macOS más adelante, habrá que aislarlos detrás de traits de Rust desde la fase 3.
6. **Licencias de los modelos:** priorizar Apache-2.0 o MIT para poder redistribuir.

### Decisiones que necesito confirmar
- [ ] ¿Aceptamos la arquitectura híbrida (Tauri/Rust + sidecar Python) o preferimos ir a Rust completo?
- [ ] ¿KokoAI como nivel gratuito en la nube (con su coste en cuotas y proveedores)?
- [ ] ¿Abordamos la autenticación de KokoMusic en su repo como parte de la fase 4?
- [ ] ¿Por qué fase empezamos? Recomendación: **Fase 0 de inmediato** (es un riesgo de seguridad real), y después la 1 y la 2.
