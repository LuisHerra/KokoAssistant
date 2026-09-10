# 🤖 KokoAssistant v2

> **Asistente de escritorio por voz inteligente, modular y de alto rendimiento para Windows.**  
> Diseñado con una arquitectura de capas de IA híbrida, ejecución local de baja latencia y control profundo del sistema operativo.

---

## ⚡ Inicio Rápido para Testers (3 Pasos)

¡No necesitas compilar nada ni tener conocimientos avanzados de programación!

1. **Instalación con 1 Clic**:
   - Haz doble clic en **`Instalar_Koko.bat`**.
   - El script comprobará tu versión de Python, creará el entorno aislado `.venv`, instalará las dependencias y generará los archivos de configuración automáticamente.

2. **Configura tus Claves de API**:
   - Abre el archivo **`.env`** que se ha generado en la carpeta.
   - Añade una clave gratuita de **Groq** (para respuestas ultra-rápidas) o de **Google Gemini**.  
     *(En el archivo `.env.example` tienes enlaces directos para conseguirlas gratis en 30 segundos).*

3. **Inicia el Asistente**:
   - Haz doble clic en **`Iniciar_Koko.bat`** para abrir la interfaz visual de escritorio, o en **`Iniciar_Consola.bat`** si prefieres interactuar por terminal de texto.
   - Si algo no funciona, ejecuta **`Diagnostico.bat`** para comprobar tu micrófono, audio y claves.

> 📖 Consulta la **[GUÍA COMPLETA PARA TESTERS](GUIA_TESTERS.md)** con listas de comandos sugeridos, pruebas y cómo reportar errores.

---

## ✨ Características Principales

- 🎙️ **Interacción por Voz Fluida**:
  - Detección de palabra de activación local (*"Alexa"*).
  - Modo streaming conversacional continuo estilo ChatGPT Voice.
  - Transcripción ultra-rápida en la nube con Groq Whisper (~250ms) y local de respaldo con Faster-Whisper.
  - Síntesis de voz natural y multilingüe con Edge-TTS y Piper local.

- 🧠 **Arquitectura Híbrida de Capas de IA**:
  - **Capa Base**: Gemini 2.0/2.5 Flash y Groq Llama 3.3 70B para respuestas inmediatas de alta velocidad.
  - **Capa Compleja / Razonamiento**: Claude 3.5 Sonnet, GPT-4o o DeepSeek Reasoner para consultas profundas y análisis de código.
  - **Capa de Investigación Web**: Búsqueda contextual en vivo con Serper (Google Search) o Perplexity Sonar.
  - **Reconfiguración en Caliente**: Puedes cambiar de modelo o capa por voz (*"usa GPT-4o para la capa compleja"*, *"configura Gemini para la capa base"*).

- 🔌 **Conexión Directa con IAs Externas (External AI Extension)**:
  - Pregunta directamente a cualquier modelo diciendo: *"Pregúntale a Claude qué opina de Rust"*, *"Consulta en Perplexity las noticias de hoy"*, *"Pregúntale a ChatGPT cómo optimizar este código"*.

- 💻 **Control Nativo del Sistema Operativo Windows**:
  - Control de volumen granular por hardware (`pycaw`).
  - Teclas multimedia del sistema (play, pausa, siguiente pista).
  - Captura y análisis de texto en el portapapeles con atajo global (`Ctrl+Alt+K`).
  - Visión multimodal de pantalla (Gemini Vision) para analizar ventanas o código visible.
  - Gestión de notas rápidas locales y calculadora matemática AST segura con conversor de unidades.
  - Detección automática de Gaming Mode (reduce consumo de CPU/VRAM al mínimo al jugar).

- 🧩 **Ecosistema de Extensiones Modulares**:
  - Spotify, Gmail, Calendario, Google Maps, Notion, Webhooks, Descargador de Medios y Suite KokoEnvironment.

---

## 🛠️ Requisitos del Sistema

- **Sistema Operativo**: Windows 10 o Windows 11 (64-bit).
- **Python**: Versión 3.9, 3.10, 3.11 o 3.12 instalada y agregada al PATH del sistema.
- **Hardware**: Micrófono funcional y altavoces o auriculares.
- **Conexión a Internet**: Necesaria para las APIs en la nube de IA y TTS.

---

## 💻 Desarrollo y Compilación (Opcional)

Si eres desarrollador y deseas compilar la interfaz de Tauri desde el código fuente:

```bash
# 1. Clonar el repositorio
git clone https://github.com/LuisHerra/KokoAssistant.git
cd KokoAssistant

# 2. Instalar dependencias de Python
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 3. Instalar dependencias de Frontend y compilar UI
cd ui
npm install
npm run build
cd ..

# 4. Ejecutar en modo desarrollo con recarga en vivo
npm run tauri:dev
```

---

## 🧪 Pruebas Automatizadas

Para verificar la integridad de todos los módulos y extensiones:

```bash
.venv\Scripts\activate
pytest -v
```

---

## 📄 Licencia

Desarrollado con ❤️ para la comunidad de KokoAssistant. Todos los derechos reservados.
