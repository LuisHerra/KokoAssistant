# Especificación del Asistente — v2

> Reescritura del documento original: mismas funcionalidades, pero con ambigüedades resueltas, huecos de seguridad señalados y estructura que se puede pasar directamente a desarrollo.

---

## 1. Acceso al sistema de archivos

**Original:** "puede buscar archivos en todo el ordenador y crear en cualquier sitio si el usuario le ha dado permiso."

**Mejora — definir el modelo de permisos, no solo el hecho de que existe:**

- Tres niveles de alcance, no uno binario:
  - **Restringido**: solo carpetas designadas (Descargas, Escritorio, carpeta de proyecto).
  - **Ampliado**: todo el disco de usuario, concedido explícitamente por sesión o de forma permanente.
  - **Elevado**: rutas de sistema — requiere siempre confirmación adicional (ver §2).
- Acciones **destructivas** (eliminar, sobrescribir, mover fuera de la carpeta origen) piden confirmación aunque el permiso "Ampliado" ya esté activo. Crear o leer no la necesitan.
- Registrar un log local de operaciones de archivo hechas por el asistente (auditoría / deshacer).

---

## 2. Autorización por voz ("palabra de control")

**Original:** una contraseña hablada activa el permiso.

**Riesgo que hay que resolver antes de implementarlo:** una frase de voz fija es trivialmente vulnerable — cualquiera cerca del micrófono, una grabación, o un altavoz reproduciendo un audio la reproduce igual de bien que el usuario real. Para acciones sensibles (borrar, apagar el equipo, git push, comprar/pagar si existiera) esto es una puerta demasiado débil.

**Recomendación:**
- Usar la palabra de control como *disparador de intención* ("quiero autorizar esto"), no como autenticación por sí sola.
- Combinarla con **verificación de locutor** (speaker verification / voice embedding contra un perfil de voz registrado), que ya es viable en local con modelos ligeros.
- La ventana de autorización concedida debe **caducar** (p. ej. 60–120 s) y aplicar solo a la acción pendiente, no dejar el modo "aceptado" abierto indefinidamente.
- Definir explícitamente qué acciones requieren esta autorización elevada: borrar archivos/carpetas, apagar/reiniciar, `git push`, ejecutar un `.exe` desconocido, dar acceso "Ampliado" al filesystem.

---

## 3. TTS — Kokoro

- Confirmar si la integración es local (modelo Kokoro corriendo en el propio equipo) o vía API de terceros — cambia latencia, coste y privacidad.
- Usar **streaming** de audio (frase a frase) en vez de esperar el texto completo, si el objetivo es sensación "tiempo real" tipo Jarvis.
- Definir voz/idioma de salida acorde al idioma detectado (ver §4) — Kokoro soporta varios locales, hay que mapear idioma detectado → voice ID.
- Definir un *fallback* (TTS del sistema operativo) si el servicio de Kokoro no responde.

---

## 4. Detección y cambio de idioma

**Problema actual:** siempre cae a español.

**Causa probable:** el idioma de respuesta está fijado por configuración de sesión/usuario en lugar de calcularse por turno.

**Comportamiento correcto a implementar:**
1. En cada consulta, ejecutar detección de idioma sobre el **texto ya transcrito** (no sobre audio crudo) con un clasificador ligero (p. ej. fastText `lid.176`, `langdetect`, o el propio detector del STT si lo expone).
2. Responder en el idioma con mayor probabilidad detectada en esa consulta — no en un idioma de sesión fijo, salvo que el usuario pida explícitamente "respóndeme siempre en X".
3. Propagar el idioma detectado a *todo* lo que dependa de locale, no solo al texto de respuesta:
   - Formato de fecha/hora (esto explica el bug de "fechas en inglés" — probablemente el locale del formateador de fechas está hardcodeado en `en-US` mientras el texto de respuesta sí se traduce).
   - Selección de voz TTS (§3).
   - Unidades (temperatura, etc.) si aplica.
4. Casos límite a definir: mensaje mixto en dos idiomas (usar el idioma dominante por nº de palabras), y frases muy cortas ("ok", "sí") donde la detección es poco fiable (mantener el idioma del turno anterior en ese caso).

---

## 5. Sistema de IA en capas

**Original:**
- Base: GeminiAPI, GroqAPI
- Research: "Serpro" (¿SerpApi?) si se detecta actualidad o la capa base responde "no tengo resultados"
- Casos complejos: Claude 3.5

**Mejoras:**
- **Aclarar la relación entre Gemini y Groq en la capa base**: ¿son fallback el uno del otro, se reparten por tipo de tarea, o corren en paralelo y se queda la primera respuesta? Esto cambia mucho la arquitectura.
- **Research**: confirmar el nombre exacto del proveedor (si es SerpApi, indicarlo así para evitar errores de integración). Definir el disparador de forma más precisa que "hace referencia a algo de la actualidad": lista de señales (fechas relativas — "hoy", "ahora", "esta semana"; nombres de eventos recientes; la propia respuesta base indicando incertidumbre) más un umbral de confianza, no solo la frase literal "no tengo resultados".
- **Casos complejos → Claude**: `claude-3.5` ya no es la generación vigente. Los modelos actuales vía API son `claude-opus-4-8`, `claude-sonnet-5` y `claude-haiku-4-5-20251001` (más `claude-fable-5` en el nivel superior). Para "complejidad alta, satisfacibilidad baja" lo razonable es apuntar a Sonnet 5 u Opus 4.8 según coste/latencia objetivo.
- Definir **"satisfacibilidad menor"** con una métrica concreta (score de confianza del modelo base, longitud/vaguedad de la respuesta, o palabras clave tipo "no puedo", "no estoy seguro") en vez de dejarlo como criterio subjetivo — si no, el enrutador no es implementable de forma determinista.
- Recomendado: documentar esto como un diagrama de flujo de decisión (consulta → capa base → ¿actualidad o "sin resultados"? → research → ¿complejidad alta? → Claude → respuesta) para que quede sin ambigüedad para quien lo implemente.

---

## 6. Comandos nativos del asistente

| Función | Estado original | Mejora a especificar |
|---|---|---|
| Subir/bajar volumen, mute, máximo | ✅ Implementado vía `sys` | — |
| Abrir/eliminar/mover/renombrar archivos y carpetas | ⚠️ Solo en la carpeta actual | Extender a todo el disco reutilizando el modelo de permisos de §1; confirmación obligatoria en eliminar/mover fuera de origen |
| GitHub (pull, push, status, checkout) | ⚠️ Incompleto | Añadir como mínimo: `branch`, `commit`, `merge`, `log`, `diff`, `stash`, `clone`. Push y checkout a rama distinta de la actual deberían requerir la autorización elevada de §2 |
| Clima y fecha en lugar X | ✅ pero con bug | Fechas en inglés fijo → aplicar el locale detectado en §4 al formateador de fecha/hora |
| Apagar / reiniciar / suspender | ❌ No añadido | Definir dos modos: inmediato y programado ("apaga en 20 min"); el programado debe ser cancelable con un comando ("cancela el apagado") |
| Temporizadores y alarmas | ❌ No añadido | CRUD completo (crear, modificar, eliminar, listar), persistencia entre reinicios de la app, notificación por TTS al cumplirse |
| Ejecutar | Definido pero no implementado | Diferenciar claramente de "abrir": *abrir* = archivo con su app asociada; *ejecutar* = lanzar un binario/`.exe` directamente (útil para juegos y programas). Ejecutar un ejecutable desconocido/no verificado podría requerir también la autorización elevada de §2 por riesgo de malware |

---

## 7. Ecosistema KokoAccount (funciones condicionadas a estar conectado)

Se mantiene la lista original, agrupada para claridad:

- **kokoMusic**: reproducir canción/artista X, siguiente, anterior, volumen independiente del volumen del sistema.
- **kokomo / wallcraft**: crear o modificar archivos según lo solicitado, o invocar las funciones ya expuestas por esas apps.
- **airme (nube)**: subir, eliminar, descargar archivos entre el dispositivo y la nube.
- **kokoAI**: variante de consulta a IA que además persiste el historial en la cuenta del usuario para consultarlo después.
- **iDo**: crear y completar metas/goals.
- **KokoStackflow**: acceder o consultar información.
- **Apps/proyectos propios**: abrir directamente cualquiera de ellos al nombrarlos.

**Pendiente de definir:** qué credenciales/entorno necesita cada integración (API key, OAuth, token de sesión) y qué pasa si el asistente detecta la intención pero la cuenta no está conectada (fallback claro: avisar y ofrecer conectar, no fallar en silencio).

---

## 8. UX

- **Atajo de teclado global**: activa/desactiva el modo escucha, en paralelo al wakeword (no lo sustituye).
- **UI con Tauri**: basada en el componente React ya compartido — confirmar si es un componente único a envolver o una librería de componentes completa, para dimensionar el trabajo de integración.

---

## Preguntas abiertas antes de pasar esto a desarrollo

1. ¿Gemini/Groq en la capa base son fallback, reparto por tarea o carrera en paralelo?
2. ¿"Serpro" es SerpApi u otro proveedor con nombre real distinto?
3. ¿Qué mecanismo de verificación de locutor se quiere usar para reforzar la palabra de control (§2)?
4. ¿El acceso "Elevado" a rutas de sistema es necesario para el caso de uso actual, o basta con Restringido/Ampliado?