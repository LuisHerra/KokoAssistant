# KokoAssistant v2 — Prompt de construcción

## Contexto y motivación

Ya construí una v1 de este asistente de voz en Python (nombre interno: KokoAssistant / KokoAI). Funcionaba así: un thread de escucha continua con Vosk (100% local) transcribía en tiempo real, otro thread comparaba la transcripción contra patrones regex predefinidos y ejecutaba funciones asociadas (Spotify, volumen, búsquedas web, una capa de IA gratuita para preguntas).

Funcionaba, pero tenía dos problemas serios que esta v2 debe resolver de raíz:

1. **Consumo excesivo en tiempo real**: la escucha continua (incluso "muteada", sin transcribir) competía por CPU con aplicaciones sensibles a la latencia, específicamente afectaba a los FPS jugando Fortnite en competitivo.
2. **Rigidez del reconocimiento**: al ser matching por patrones exactos (no NLU), si no decías la frase exacta no lo detectaba, los comandos se sentían "toscos" y se pisaban entre sí. No había comprensión de lenguaje natural real.

Además, Vosk no maneja bien mi patrón de habla real, que mezcla español/inglés/francés en la misma conversación (code-switching).

## Objetivo de esta v2

Construir un asistente de voz conversacional personal, con la fluidez de conversación de un ChatGPT/Grok en modo voz, pero:
- Ejecutándose en mi propio ordenador (con GPU dedicada disponible).
- Con consumo de recursos prácticamente nulo cuando está en reposo/background, y validado con métricas reales (no impacto en juegos competitivos).
- Con comprensión de lenguaje natural real (no regex), multiidioma (ES/EN/FR mínimo, con code-switching).
- Con dos modos de recursos que cambian automáticamente: **modo bajo consumo** (cuando detecta un proceso de juego en foreground, delega el cómputo pesado a servicios cloud gratuitos) y **modo calidad** (todo en local aprovechando la GPU).
- Con permisos de ejecución graduales y controlados por el usuario (sandbox agent-driven), nunca ejecución de código arbitrario sin control.
- Disponible en dos interfaces: una versión con UI y una **versión headless/consola pura**, ambas construidas sobre el mismo núcleo (el core no debe depender de la UI).
- 100% gratuito en su operación estándar, usando exclusivamente capas gratuitas de servicios (el usuario aporta sus propias API keys gratuitas, BYOK).

## Principios de diseño (no negociables)

1. **Nunca proceso pesado en continuo.** Todo lo que consuma CPU/GPU de forma no trivial se activa bajo demanda (wake-word) y se apaga inmediatamente después.
2. **El core es agnóstico de interfaz.** La lógica de wake-word → STT → NLU → acción → TTS vive en una librería/servicio independiente. La UI gráfica y el modo consola son dos clientes finos sobre el mismo core (idealmente comunicándose por IPC local o una API HTTP/WebSocket local).
3. **BYOK (Bring Your Own Key).** El usuario configura sus propias claves gratuitas (Groq, Gemini, etc.). El sistema nunca debe requerir una key propietaria del proyecto.
4. **Privacidad configurable, no forzada.** El usuario elige, por componente (STT, NLU, TTS), si prefiere local o cloud. Local siempre debe ser una opción viable, no un añadido de segunda categoría.
5. **Ejecución de acciones segura por defecto.** Ninguna acción con efectos reales (ejecutar código, tocar archivos, comandos de sistema) se dispara sin pasar por el permission broker. Nada de `run_arbitrary_shell_command` sin sandboxing.
6. **Extensible por plugins/tools.** Cada capacidad (Spotify, volumen, búsqueda web, git status, clima...) es un "tool" con un schema tipado — no lógica ad-hoc mezclada en el router de intents.

## Decisión de build vs. reuse

Antes de construir la orquestación de audio a mano, se evaluaron proyectos existentes para no reinventar partes ya resueltas y maduras:

- **qwen-audio-agent** (Alibaba/DashScope, Apache 2.0): runtime de voz full-duplex con interrupción natural, que delega la ejecución de tareas a agentes de código externos vía **ACP (Agent Client Protocol)** — soporta directamente Codex, OpenClaw, OpenCode, Qoder, Hermes, CodeBuddy. La conversación continúa mientras una tarea de fondo se ejecuta, y el resultado vuelve solo al hilo. Se descarta como núcleo porque usa un modelo de habla-a-habla monolítico en la nube (no permite intercambiar STT/TTS por componentes locales) y no tiene capa de wake-word/bajo consumo en reposo. **Se adopta su idea central**: desacoplar la capa de voz de la capa de "cerebro/ejecución" mediante un protocolo de agente estándar (ACP), delegando las tareas de desarrollo a Codex/Claude Code en vez de reimplementar esa lógica.
- **Pipecat** (Daily, Python, open-source, v1.0): framework de pipeline de "frame processors" (STT → lógica → TTS) con más de 60 integraciones de proveedores intercambiables, VAD y turn-taking resueltos, manejo de interrupciones (barge-in) nativo, y streaming de TTS solapado con la generación del LLM. **Se adopta como núcleo de orquestación de audio**, sustituyendo la construcción manual de estas partes (antes repartidas en las Fases 1 y 5).
- **LiveKit Agents**: descartado como base — está optimizado para escenarios WebRTC/telefonía/multi-participante, lo cual es sobredimensionado para un asistente personal de un único usuario en una máquina local. Queda como opción futura si se quisiera acceso remoto multi-dispositivo.

Con esta decisión, el trabajo propio se concentra en las piezas que ningún framework existente resuelve para este caso concreto: el detector de wake-word con router de modo (gaming/normal), la integración ACP hacia Codex/Claude Code, el permission broker con sandboxing, y el pulido de personalidad/voz.

## Arquitectura propuesta

```
[Micrófono]
    │
    ▼
┌─────────────────────┐
│  Wake-word detector  │  ← siempre activo, consumo mínimo (openWakeWord/Porcupine)
│  (proceso separado,  │     pieza propia — ningún framework existente la cubre
│   prioridad baja)    │     para este caso de uso
└─────────────────────┘
    │ (trigger: arranca sesión Pipecat)
    ▼
┌─────────────────────┐     ┌──────────────────────────┐
│   Mode router        │────▶│ ¿Proceso de juego en      │
│                       │◀────│ foreground? → selecciona  │
└─────────────────────┘     │ proveedores STT/TTS de   │
    │                        │ la sesión Pipecat         │
    ▼                        └──────────────────────────┘
┌───────────────────────────────────────────────────────┐
│                  Pipecat pipeline                       │
│  (núcleo de orquestación — VAD, turn-taking,             │
│   interrupción/barge-in y streaming ya resueltos)        │
│                                                           │
│  STT plugin:                       TTS plugin:            │
│   local  → faster-whisper (GPU)     local → Piper/Kokoro   │
│   cloud  → Groq Whisper (BYOK)      cloud → edge-tts       │
│                                                           │
│  Lógica intermedia (processor propio):                   │
│   clasifica intención con salida JSON                    │
│   (Groq Llama / Gemini Flash, BYOK) → intent + params     │
│   → confianza/score                                       │
└───────────────────────────────────────────────────────┘
    │
    ├── tarea simple (volumen, Spotify, clima, búsqueda web)
    │        │
    │        ▼
    │   ┌─────────────────────┐
    │   │  Permission broker    │  niveles: solo-lectura /
    │   │                       │  sandbox / confirmar / auto
    │   └─────────────────────┘
    │        │
    │        ▼
    │   ┌─────────────────────┐
    │   │  Tool execution layer │  registry de tools tipadas propias
    │   │  (subprocess aislado,  │  (Spotify, git status, volumen,
    │   │   AppContainer/bwrap)  │   búsqueda web, etc.)
    │   └─────────────────────┘
    │
    └── tarea de desarrollo (repos, código, análisis) ──▶ ┌─────────────────────┐
                                                            │  ACP (Agent Client   │  delega en Codex /
                                                            │  Protocol)           │  Claude Code como
                                                            │  + permission broker  │  "cerebro" externo,
                                                            └─────────────────────┘  ejecución en paralelo
                                                                     │              a la conversación
                                                                     ▼
                                                          resultado vuelve al
                                                          hilo de conversación
                                                          (patrón tomado de
                                                          qwen-audio-agent)
    │
    ▼ (respuesta final, cualquiera de las ramas)
┌─────────────────────┐
│   TTS (streaming,     │  gestionado por el plugin TTS de Pipecat,
│   por frase, sin      │  no se espera la respuesta completa del LLM
│   esperar respuesta    │
│   completa)            │
└─────────────────────┘
    │
    ▼
[Altavoces]
```

Componentes de soporte transversales:
- **Metadata store** (SQLite ligero): carpetas de proyecto visitadas, historial de comandos, preferencias de modo por usuario, cache de intents frecuentes.
- **Config layer**: perfiles de voz/idioma/modelo por usuario, mapeo de wake-words, umbrales de confianza NLU, niveles de sandbox por tool.
- **Telemetría local** (opcional, solo local): CPU/RAM/latencia por componente, para validar continuamente que el modo gaming no degrada FPS.

## Stack tecnológico decidido

| Componente | Modo bajo consumo (gaming) | Modo calidad (normal) |
|---|---|---|
| Wake-word | openWakeWord (siempre activo, pieza propia) | igual |
| Orquestación de audio | **Pipecat** (VAD, turn-taking, interrupción y streaming ya resueltos, no se construye a mano) | igual |
| STT (plugin Pipecat) | Groq Whisper API (BYOK, cloud) | faster-whisper `large-v3`/`large-v3-turbo` local (GPU, int8, CTranslate2) |
| NLU / intents (processor propio dentro de Pipecat) | Groq Llama (salida JSON) | igual, con Gemini Flash como fallback de cuota |
| TTS (plugin Pipecat) | Piper (local, mínimo CPU) | Kokoro-82M voz `bm_lewis` (GPU local) o edge-tts `en-GB-RyanNeural` |
| Tareas de desarrollo | **ACP hacia Codex/Claude Code** como cerebro externo (patrón de qwen-audio-agent), en paralelo a la conversación | igual |
| Tools simples propias | subprocess directo (Spotify, volumen, búsqueda web, clima) | igual |
| Offload no crítico | — | Hugging Face Spaces para tareas asíncronas (transcripción larga, generación diferida) |
| Sandbox | AppContainer (Windows) / bubblewrap (Linux), envolviendo tanto tools propias como llamadas ACP | igual |

## Requisitos no funcionales

- **Latencia percibida objetivo**: <1.5s desde fin de frase hablada hasta inicio de la respuesta en voz (TTS por streaming de frases, no esperar la respuesta completa).
- **Consumo en reposo**: <2% de un core de CPU en continuo (wake-word), 0% de GPU fuera de una interacción activa.
- **Impacto en juego**: variación de FPS medible <3% con el asistente en modo bajo consumo activo y en uso durante la partida (validar con benchmark propio, no solo teoría).
- **Multiidioma real**: debe transcribir y responder correctamente frases que mezclan ES/EN/FR en la misma oración.
- **Coste operativo**: 0€ en el flujo estándar, dependiente solo de tiers gratuitos con claves propias del usuario.

## Interfaces

1. **Core/daemon**: servicio en background (systemd/servicio de Windows) que expone el pipeline completo vía IPC local (socket Unix / named pipe, o WebSocket en `localhost`).
2. **Cliente GUI**: interfaz gráfica para configuración (voces, idiomas, permisos, wake-word), visualización de historial y control de niveles de sandbox por shortcut.
3. **Cliente consola (headless)**: mismo core, sin dependencias gráficas, pensado para usuarios que quieran correrlo en un servidor/máquina sin entorno de escritorio o simplemente prefieran terminal. Debe soportar los mismos comandos de voz y, adicionalmente, un modo texto puro (input por teclado) para debugging o entornos sin micrófono.

## Fases de desarrollo propuestas

**Fase 0 — Validación de arquitectura (1-2 días)**
- Prototipo del wake-word aislado, medir RTF/CPU real en la máquina objetivo, con y sin juego corriendo en paralelo.
- Prototipo mínimo de Pipecat (pipeline STT→eco→TTS con proveedores dummy) para confirmar que arranca/para limpiamente al disparo del wake-word y medir la latencia de arranque de sesión.

**Fase 1 — Core pipeline mínimo (MVP)**
- Wake-word disparando una sesión de **Pipecat** con STT local (faster-whisper) y TTS local (Piper), sin router de modo todavía.
- Processor de intents propio (un único proveedor NLU, sin fallback) + 3-4 tools simples directas (volumen, búsqueda web, hora/clima).
- Sin sandbox todavía (whitelist fija de tools seguras). Sin modo consola todavía (solo validar el core).
- *Nota*: al apoyarse en Pipecat, esta fase ya incluye VAD y manejo básico de turno de conversación sin trabajo adicional — antes era un desarrollo propio de varios días.

**Fase 2 — Router de modo + BYOK cloud**
- Detección de proceso de juego en foreground y cambio automático de proveedores STT/TTS dentro de la misma sesión Pipecat (swap de plugin, no reescritura de pipeline).
- Integración Groq (STT + NLU) como alternativa cloud, configuración de claves de usuario.
- Métricas de latencia y consumo por modo, comparadas contra los objetivos no funcionales.

**Fase 3 — Permission broker, sandbox real e integración ACP**
- Niveles de permiso configurables, shortcut de teclado para elevar temporalmente.
- Sandboxing real (AppContainer/bwrap) para tools que ejecutan código o tocan el sistema.
- Integración **ACP hacia Codex/Claude Code** para tareas de desarrollo (estado de repos, análisis de código), con ejecución en paralelo a la conversación y resultado devuelto al hilo — patrón adoptado de qwen-audio-agent, en vez de construir un tool registry propio para estas tareas.

**Fase 4 — Cliente consola + empaquetado**
- Extraer el core (wake-word + sesión Pipecat + processors propios + ACP) a un servicio independiente de la UI.
- Construir el cliente headless como consumidor del mismo core.
- Documentar instalación para ambos (GUI y consola).

**Fase 5 — Pulido conversacional**
- Ajuste fino de los parámetros de turn-taking/interrupción que ya trae Pipecat (sensibilidad de barge-in, timeouts de silencio) en vez de implementarlos desde cero.
- Personalización de personalidad/voz (perfil "Jarvis" con Kokoro `bm_lewis` o edge-tts `en-GB-RyanNeural` como opciones out-of-the-box).
- Offload opcional a Hugging Face Spaces para tareas no críticas en latencia.

## Criterios de éxito

- El asistente no es perceptible en el impacto de FPS durante una partida competitiva (medido, no asumido).
- Un comando dicho con fraseo natural y variable (no una frase memorizada) se interpreta correctamente en la mayoría de intentos.
- Frases que mezclan idiomas se transcriben sin degradación notable.
- Ninguna acción con efectos reales en el sistema ocurre sin pasar por el nivel de permiso configurado.
- El mismo core funciona idénticamente desde la GUI y desde la consola, sin lógica duplicada.

---

*Este documento es la especificación base para iniciar la construcción. Cada fase debe cerrarse con una validación de métricas antes de pasar a la siguiente — especialmente la Fase 0, que condiciona si la arquitectura de wake-word elegida es viable en el hardware real antes de invertir tiempo en el resto del pipeline.*

*Nota sobre la estrategia de construcción: se prioriza reutilizar Pipecat como núcleo de orquestación de audio y el protocolo ACP para delegar tareas de desarrollo en Codex/Claude Code, en vez de reimplementar VAD, turn-taking, interrupciones o un tool registry propio para tareas de código. El trabajo propio queda acotado a: wake-word + router de modo, los processors de intents/tools simples, el permission broker/sandbox, y el cliente consola. Si en el futuro alguna limitación de Pipecat o ACP obliga a sustituir esa pieza, debe documentarse aquí el motivo antes de volver a una implementación manual.*