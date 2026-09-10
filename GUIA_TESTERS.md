# 📋 Guía Completa para Testers — KokoAssistant v2

¡Bienvenido al equipo de pruebas beta de **KokoAssistant**!  
Esta guía está pensada para que puedas configurar el asistente en pocos minutos, probar todas sus capacidades y reportar incidencias de forma fácil y efectiva.

---

## 🚀 1. Puesta en Marcha en 3 Pasos

### Paso 1: Instalación Automática
Haz doble clic en **`Instalar_Koko.bat`**.  
El instalador creará el entorno aislado `.venv`, descargará todas las librerías necesarias y generará los archivos de configuración.

> Si no tienes Python instalado, el instalador te avisará y te dará el enlace directo. Asegúrate de instalar **Python 3.10 o superior** y marcar la casilla **"Add Python to PATH"**.

### Paso 2: Configurar tus Claves de API (¡Gratuitas!)
Abre el archivo **`.env`** que se ha creado en la carpeta principal.  
Solo necesitas **una** de estas dos claves gratuitas para que todo funcione:

1. **Groq (Recomendada — Velocidad extrema ~250ms)**:
   - Entra en: [https://console.groq.com/keys](https://console.groq.com/keys)
   - Inicia sesión (con Google o GitHub) y haz clic en *Create API Key*.
   - Copia la clave en `.env`: `GROQ_API_KEY=gsk_tu_clave_aqui`

2. **Google Gemini (Recomendada — Inteligencia multimodal y contexto)**:
   - Entra en: [https://aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)
   - Haz clic en *Create API key*.
   - Copia la clave en `.env`: `GEMINI_API_KEY=AIza_tu_clave_aqui`

*(Opcional: Si tienes cuentas de Anthropic/Claude, OpenAI/ChatGPT, Perplexity o DeepSeek, también puedes añadirlas para probar la delegación directa).*

### Paso 3: Iniciar Koko
Haz doble clic en:
- **`Iniciar_Koko.bat`**: Abre la interfaz visual de escritorio completa.
- **`Iniciar_Consola.bat`**: Si prefieres interactuar escribiendo por terminal de texto.

---

## 🔍 2. ¿Problemas? Comprobación de Salud en 1 Clic

Si Koko no te escucha, no reproduce voz o no responde:
1. Haz doble clic en **`Diagnostico.bat`**.
2. El script revisará automáticamente tu micrófono, tus altavoces, tus librerías y la validez de tus claves de API.
3. Te generará un informe limpio en pantalla y guardará un archivo en:  
   `C:\Usuarios\<TuUsuario>\.koko\diagnostico.txt`

---

## 🎯 3. Batería de Pruebas Recomendadas (Checklist de Testing)

Puedes interactuar hablando por micrófono (diciendo la palabra de activación *"Alexa"* o usando el botón de la interfaz) o escribiendo en la consola:

### A. Comandos de Sistema y Control de Audio
- [ ] *"Pon el volumen al 50%"* o *"Sube el volumen"* -> Debe ajustar el volumen real de Windows.
- [ ] *"Silencia el audio"* o *"Volumen al máximo"* -> Comprueba los límites de sonido.
- [ ] *"Pausa el vídeo"* o *"Reanuda el vídeo"* -> Envía pulsaciones multimedia globales.

### B. Productividad y Notas Rápidas
- [ ] *"Apunta comprar café y leche"* -> Debe guardar la nota en tu archivo local de notas.
- [ ] *"Muestra mis notas"* o *"Qué notas tengo"* -> Debe listarte tus notas guardadas.
- [ ] *"Busca en mis notas café"* -> Debe filtrar y mostrar las notas coincidentes.

### C. Calculadora y Conversión de Unidades Local
- [ ] *"Cuánto es el 15% de 340"* -> Debe responder 51.0 al instante sin llamar a IAs lentas.
- [ ] *"Calcula (25 * 4) + 150"* -> Debe evaluar la fórmula matemática de forma segura.
- [ ] *"Convierte 100 kilómetros a millas"* -> Conversión precisa de unidades.
- [ ] *"Cuántos días faltan para Navidad"* -> Cálculo de fechas locales.

### D. Búsqueda e Información en Tiempo Real
- [ ] *"Qué tiempo hace en Madrid"* -> Debe consultar el servicio meteorológico.
- [ ] *"Quién ganó la última carrera de Fórmula 1"* -> Debe realizar una búsqueda web enriquecida y resumir el resultado.

### E. Delegación Directa en IAs Externas (External AI)
*(Requiere haber configurado las claves correspondientes en `.env` o en la pestaña de Extensiones)*:
- [ ] *"Pregúntale a Claude qué ventajas tiene Rust frente a C++"*
- [ ] *"Consulta en Perplexity las noticias más recientes sobre inteligencia artificial"*
- [ ] *"Pregúntale a ChatGPT cómo resumir un PDF"*
- [ ] *"Pregúntale a DeepSeek qué es la complejidad ciclomática"*

### F. Reconfiguración Dinámica de Capas de IA
- [ ] *"Usa GPT-4o para la capa compleja"* -> Koko confirmará que la capa de razonamiento ha cambiado a GPT-4o.
- [ ] *"Configura Gemini para la capa base"* -> Cambia el modelo de respuestas rápidas a Gemini.
- [ ] *"Establece Perplexity como capa de investigación web"* -> Las búsquedas pasarán a usar Sonar.

### G. Análisis Multimodal de Pantalla y Portapapeles
- [ ] Selecciona cualquier texto en tu navegador o editor y pulsa **`Ctrl + Alt + K`**. Luego di: *"Explícame esto"* o *"Traduce esto al inglés"*.
- [ ] Di: *"Analiza lo que hay en mi pantalla"* -> Koko capturará una instantánea y la analizará con Gemini Vision.

### H. Pruebas Multilingües
- [ ] Háblale o escríbele en inglés: *"What time is it in Tokyo?"* -> Debe contestar en inglés nativo.
- [ ] Háblale en francés o catalán -> Debe detectar el idioma y responderte en el mismo.

---

## 🐛 4. Cómo Reportar un Fallo o Sugerencia

Si encuentras cualquier error, comportamiento inesperado o tienes una idea de mejora:

1. **Ejecuta `Diagnostico.bat`**:
   - Guarda el archivo `C:\Users\<TuUsuario>\.koko\diagnostico.txt`.
2. **Revisa el archivo de auditoría**:
   - Encontrarás un registro detallado de las acciones y errores en:  
     `C:\Users\<TuUsuario>\.koko\audit.jsonl`
3. **Envía tu reporte**:
   - Adjunta `diagnostico.txt` y describe brevemente:
     - Qué comando dijiste o escribiste.
     - Qué esperabas que hiciera.
     - Qué hizo en su lugar.

¡Muchísimas gracias por ayudarnos a hacer de KokoAssistant el mejor asistente de escritorio por voz!
