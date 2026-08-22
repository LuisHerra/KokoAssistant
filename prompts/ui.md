# Prompt: UI del asistente en Tauri

> Pensado para pegar directamente en un agente de código (Claude Code, Cursor, etc.). Asume que el componente `Strands` (React + `ogl`, ya definido) está disponible en el proyecto.

---

## Objetivo

Construir la ventana principal del asistente en **Tauri + React**. Es una interfaz minimalista, de una sola pantalla, cuyo elemento central es `<Strands />` reaccionando en tiempo real a la voz del usuario. Todo lo demás (texto, ajustes) es secundario y discreto: la animación es el protagonista, la UI de chrome debe casi desaparecer cuando no se usa.

---

## Dirección de diseño

**Paleta** (fondo casi negro, no negro puro, para que el glow de los strands tenga profundidad):
- `--bg`: `#0A0A0C`
- `--bg-elevated`: `#131316` (panel de ajustes, cápsula de texto)
- `--fg`: `#E8E6E3`
- `--fg-muted`: `#8A8892`
- Acentos = los mismos colores que ya usa `Strands` por defecto (`#EF4444`, `#7C3AED`, `#06B6D4`), no se inventan nuevos — la app y la animación comparten paleta.

**Tipografía** (evitar Inter/system-ui genérico):
- UI/labels: **Space Grotesk** — geométrica, con carácter, legible en tamaños pequeños.
- Transcripción / estado del asistente: **IBM Plex Mono** — le da sensación de "lectura HUD/técnica", coherente con un asistente que escucha y procesa.
- Nada de negritas decorativas ni jerarquías grandes: nivel único de peso por rol (400 UI, 500 énfasis puntual).

**Layout:** lienzo `Strands` a pantalla completa como fondo ambiental. Todo lo demás flota encima con espacio negativo generoso:

```
┌──────────────────────────────────────────┐
│                                    ⚙       │  ← ajustes, esquina sup. derecha
│                                            │
│           [ Strands a pantalla            │
│             completa, reactivo ]          │
│                                            │
│                                            │
│         ⌄ transcripción (aparece solo     │
│           mientras hay actividad) ⌄        │
│        ┌────────────────────────┐        │
│        │  escribe o habla...    │ ⌨       │  ← cápsula inferior central
│        └────────────────────────┘        │
└──────────────────────────────────────────┘
```

**Elemento "signature" (el único riesgo estético permitido):** el propio `Strands` es el signature. No se le añade glassmorphism, sombras ni bordes decorativos alrededor — cuanto más limpio el entorno, más protagonismo tiene la animación. Todo el resto de la interfaz debe leer como "silencioso a propósito".

---

## Estados del asistente → props de `Strands`

Definir un estado global (`idle | listening | thinking | speaking`) que anima las props de `Strands` con transiciones suaves (lerp de ~300–500ms), no saltos bruscos:

| Estado | count | speed | amplitude | glow | colors | Notas |
|---|---|---|---|---|---|---|
| `idle` | 2 | 0.15 | 0.3 | 1.4 | 1 color apagado (`#7C3AED` a baja intensidad) | Respiración lenta, casi estática |
| `listening` | 3 | **reactivo al micrófono** | **reactivo al micrófono** | 2.6 | paleta completa | Ver mapeo de audio abajo |
| `thinking` | 3 | 0.8 constante | 0.6 constante | 3 | hueShift animado lentamente | Movimiento continuo pero sin picos, para no parecer "escuchando" |
| `speaking` | 3–4 | **reactivo a la amplitud del audio TTS** | reactivo | 3.2 | paleta completa | Igual que listening pero atado a la salida, no a la entrada |

**Mapeo de audio → props (listening/speaking):**
- Usar Web Audio API (`AnalyserNode`) sobre el stream del micrófono (o del audio TTS en `speaking`).
- Tomar el RMS/volumen normalizado (0–1) por frame y mapear:
  - `amplitude = 0.3 + rms * 1.2`
  - `speed = 0.3 + rms * 0.9`
  - `glow = 2.2 + rms * 1.2`
- Suavizar con un filtro exponencial simple (`value = prev * 0.85 + new * 0.15`) para que no "tiemble" con cada micro-pico.

---

## Interacción por texto

- La cápsula inferior es un input siempre visible pero minimalista (sin borde grueso, solo `--bg-elevated` con esquinas suaves).
- Icono de teclado a la derecha de la cápsula: alterna entre "modo voz" (placeholder "habla o escribe...") y foco directo en el input.
- Al escribir y enviar, el estado pasa a `thinking` igual que si hubiera sido por voz — la vía de entrada no debe cambiar el resto del pipeline visual.
- La transcripción en vivo (STT parcial) aparece como texto pequeño en `IBM Plex Mono`, `--fg-muted`, justo encima de la cápsula, y se desvanece (fade out, no desaparece de golpe) unos segundos después de que el asistente termine de responder.

---

## Ajustes

- Icono de engranaje, esquina superior derecha, opacidad baja en reposo (`~0.4`) y `1` al hover — parte del criterio de "chrome que casi desaparece".
- Al pulsarlo, un panel lateral (no modal centrado — mantiene la vista de `Strands` visible) desde el borde derecho, fondo `--bg-elevated`, con:
  - Selección de idioma forzado (o "automático", por defecto).
  - Alcance de permisos de archivos (Restringido / Ampliado / Elevado — ver spec del asistente).
  - Conexión de cuenta KokoAccount (estado conectado/desconectado).
  - Toggle de wakeword on/off (redundante con el atajo de teclado, pero visible).
  - Selección de voz TTS (Kokoro).

---

## Especificaciones técnicas de Tauri

- Ventana **sin marco** (`decorations: false`) con fondo transparente (`transparent: true`) si se quiere que sobresalga sobre el escritorio; si no, `--bg` sólido a pantalla completa — decidir según si el asistente vive "flotando" o en su propia ventana estándar.
- `alwaysOnTop` configurable desde ajustes, no fijo por defecto.
- Icono en la bandeja del sistema (`tray`) con menú mínimo: Mostrar/Ocultar, Activar/Desactivar wakeword, Salir.
- Atajo de teclado global (registrado vía plugin de Tauri, no solo a nivel de ventana) para activar/desactivar el modo escucha, tal como se especificó en el documento del asistente.
- El render de `Strands` debe seguir corriendo (o pausarse explícitamente) según si la ventana está minimizada — pausar el `requestAnimationFrame` cuando la ventana no es visible, para no gastar GPU en segundo plano.

---

## Estructura de componentes sugerida

```
src/
  App.tsx
  components/
    Strands.jsx           # ya existe, no tocar la lógica del shader
    Strands.css
    AssistantCanvas.tsx    # wrapper: conecta estado global -> props de Strands
    InputCapsule.tsx       # cápsula de texto + icono teclado
    TranscriptOverlay.tsx  # texto STT/respuesta, fade in/out
    SettingsPanel.tsx      # panel lateral de ajustes
    SettingsToggle.tsx     # icono engranaje
  hooks/
    useAssistantState.ts   # idle/listening/thinking/speaking
    useMicAnalyser.ts       # AnalyserNode -> valores suavizados 0-1
    useGlobalShortcut.ts    # integración con el plugin de atajos de Tauri
```

---

## Requisitos de rendimiento

- El único elemento con animación continua de alto coste debe ser `Strands` (WebGL); todo lo demás (fade de la transcripción, opacidad del engranaje) se anima con CSS transitions, no con JS por frame.
- `useMicAnalyser` debe usar `requestAnimationFrame` propio, desacoplado del loop de render de React (actualizar un `ref`, no `state`, para no re-renderizar el árbol de componentes en cada frame de audio).
- Verificar los 60fps con la ventana en tamaño real antes de dar por cerrada la integración — si `glass={true}` cuesta demasiado en el hardware objetivo, dejarlo desactivado por defecto y como opción en ajustes.

---

## Checklist de entrega

- [ ] `Strands` a pantalla completa como fondo, sin recortes ni scroll.
- [ ] Transición suave entre los 4 estados (sin saltos de props).
- [ ] Reactividad real al micrófono en `listening` (no una animación pregrabada).
- [ ] Cápsula de texto funcional con toggle voz/teclado.
- [ ] Panel de ajustes lateral, no modal centrado.
- [ ] Ventana Tauri configurada (frameless/transparent según decisión, tray, atajo global).
- [ ] 60fps sostenidos con la animación activa.

## Prompt para strands es: 
## Integrate the <Strands /> component from React Bits

You are helping integrate an open-source React component into an existing application.

### Component: Strands
### Variant: JavaScript + CSS
### Dependencies: ogl

---

### Usage Example
```jsx
import Strands from './Strands';

<div style={{ width: '100%', height: '600px', position: 'relative' }}>
  <Strands
    colors={["#EF4444","#7C3AED","#06B6D4"]}
    count={3}
    speed={0.5}
    amplitude={1}
    waviness={1}
    thickness={0.7}
    glow={2.6}
    taper={3}
    spread={1}
    intensity={0.6}
    saturation={1.5}
    opacity={1}
    scale={1.5}
    glass={false}
    refraction={1}
    dispersion={1}
    glassSize={1}
  />
</div>
```

### Props
| Prop | Type | Default | Description |
|------|------|---------|-------------|
| colors | string[] | ["#FF4242", "#7C3AED", "#06B6D4", "#EAB308"] | Palette of hex colors cycled across the strands. Pass an empty array to use the built-in rainbow spectrum. |
| count | number | 3 | Number of strands woven through the animation. |
| speed | number | 0.5 | How quickly the strands ripple and flow. |
| amplitude | number | 1 | Vertical reach of each strand as it waves up and down. |
| waviness | number | 1 | Density of the curves along each strand. |
| thickness | number | 0.7 | Width of each glowing strand. |
| glow | number | 2.6 | Strength of the luminous bloom around the strands. |
| taper | number | 3 | How sharply the strands fade out toward the edges. |
| spread | number | 1 | Separation between strands so they fan out instead of overlapping. |
| hueShift | number | 0 | Rotates the colors around the strands for variation. |
| intensity | number | 0.6 | Overall brightness and energy of the effect. |
| saturation | number | 1 | Vibrance of the colors. Above 1 makes them more intense, below 1 fades to grayscale. |
| opacity | number | 1 | Overall transparency of the rendered strands. |
| scale | number | 1 | Zooms the whole effect in or out to make the strands bigger or smaller. |
| glass | boolean | false | Renders the strands inside a refractive glass ball. |
| refraction | number | 1 | How strongly the glass ball bends the light passing through it. |
| dispersion | number | 1 | Amount of rainbow color separation along the edges of the glass ball. |
| glassSize | number | 1 | Size of the glass ball relative to the canvas. |

### Full Component Source
```jsx
import { Renderer, Program, Mesh, Color, Triangle, RenderTarget } from 'ogl';
import { useEffect, useRef } from 'react';

import './Strands.css';

const MAX_STRANDS = 12;
const MAX_COLORS = 8;

const VERT = `#version 300 es
in vec2 position;
void main() {
  gl_Position = vec4(position, 0.0, 1.0);
}
`;

const FRAG = `#version 300 es
precision highp float;

uniform float uTime;
uniform vec2 uResolution;
uniform vec3 uColors[${MAX_COLORS}];
uniform int uColorCount;
uniform int uStrandCount;
uniform float uSpeed;
uniform float uAmplitude;
uniform float uWaviness;
uniform float uThickness;
uniform float uGlow;
uniform float uTaper;
uniform float uSpread;
uniform float uHueShift;
uniform float uIntensity;
uniform float uOpacity;
uniform float uScale;
uniform float uSaturation;

out vec4 fragColor;

const float PI = 3.14159265;

vec3 spectrum(float t) {
  return 0.5 + 0.5 * cos(2.0 * PI * (t + vec3(0.00, 0.33, 0.67)));
}

vec3 samplePalette(float t) {
  t = fract(t);
  float scaled = t * float(uColorCount);
  int idx = int(floor(scaled));
  float blend = fract(scaled);
  int nextIdx = idx + 1;
  if (nextIdx >= uColorCount) nextIdx = 0;
  return mix(uColors[idx], uColors[nextIdx], blend);
}

vec3 strandColor(float t) {
  if (uColorCount > 0) return samplePalette(t);
  return spectrum(t);
}

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uResolution) / uResolution.y;
  uv /= max(uScale, 0.0001);

  float e = 0.06 + uIntensity * 0.94;
  float env = pow(max(cos(uv.x * PI * 1.3), 0.0), uTaper);

  vec3 col = vec3(0.0);

  for (int i = 0; i < ${MAX_STRANDS}; i++) {
    if (i >= uStrandCount) break;

    float fi = float(i);
    float ph = fi * 1.7 * uSpread;
    float freq = (2.0 + fi * 0.35) * uWaviness;
    float spd = 1.4 + fi * 1.2;

    float tt = uTime * uSpeed;
    float w = sin(uv.x * freq + tt * spd + ph) * 0.60
            + sin(uv.x * freq * 1.1 - tt * spd * 0.7 + ph * 1.7) * 0.40;

    float amp = (0.1 + 0.02 * e) * env * uAmplitude;
    float y = w * amp;

    float d = abs(uv.y - y);
    float thick = (0.001 + 0.05 * e) * (0.35 + env) * uThickness;
    float g = thick / (d + thick * 0.45);
    g = g * g;

    float h = fi / float(uStrandCount) + uv.x * 0.30 + uTime * 0.04 + uHueShift;
    col += strandColor(h) * g * env;
  }

  col *= 0.45 + 0.7 * e;
  col = 1.0 - exp(-col * uGlow);

  float gray = dot(col, vec3(0.2126, 0.7152, 0.0722));
  col = max(mix(vec3(gray), col, uSaturation), 0.0);

  float lum = max(max(col.r, col.g), col.b);
  float alpha = clamp(lum, 0.0, 1.0) * uOpacity;

  fragColor = vec4(col * uOpacity, alpha);
}
`;

const GLASS_FRAG = `#version 300 es
precision highp float;

uniform sampler2D uScene;
uniform vec2 uResolution;
uniform float uRadius;
uniform float uRefraction;
uniform float uDispersion;

out vec4 fragColor;

vec2 toUv(vec2 p) {
  return p * (uResolution.y / uResolution) + 0.5;
}

void main() {
  vec2 p = (gl_FragCoord.xy - 0.5 * uResolution) / uResolution.y;
  float d = length(p);
  float r = uRadius;

  float edge = fwidth(d) * 1.5;
  float mask = 1.0 - smoothstep(r - edge, r + edge, d);
  if (mask <= 0.0) {
    fragColor = vec4(0.0);
    return;
  }

  // sphere height: 0 at the rim, 1 at the center
  float z = sqrt(max(r * r - d * d, 0.0)) / r;
  float nd = d / r; // 0 at the center, 1 at the rim

  // refraction is confined to a narrow band near the rim; the rest stays undistorted
  vec2 dir = d > 0.0 ? p / d : vec2(0.0);
  float lens = smoothstep(0.85, 1.0, nd) * pow(nd, 6.0);
  vec2 offset = -dir * lens * uRefraction * 0.15;
  vec2 disp = -dir * lens * uDispersion * 0.012;

  vec3 light;
  light.r = texture(uScene, toUv(p + offset - disp)).r;
  light.g = texture(uScene, toUv(p + offset)).g;
  light.b = texture(uScene, toUv(p + offset + disp)).b;

  // neutral fresnel rim (no color tint so the glass stays clear)
  float fres = pow(1.0 - z, 3.0);
  vec3 rim = vec3(1.0) * fres * 0.18;

  // specular highlight from the upper-left
  vec2 lightDir = normalize(vec2(-0.55, 0.6));
  float spec = pow(max(dot(p / max(r, 1e-4), lightDir), 0.0), 6.0);
  spec *= smoothstep(r, r * 0.55, d);

  vec3 emissive = light + rim + vec3(spec) * 0.4;
  float emissiveA = clamp(max(max(emissive.r, emissive.g), emissive.b), 0.0, 1.0);

  // almost clear glass body: only a faint neutral darkening, mostly near the rim
  float bodyA = 0.05 + fres * 0.05;

  // composite emissive light over the clear body (premultiplied)
  float outA = emissiveA + bodyA * (1.0 - emissiveA);
  vec3 outRGB = emissive;

  outRGB *= mask;
  outA *= mask;

  fragColor = vec4(outRGB, outA);
}
`;

const buildPalette = colors => {
  const filled = colors && colors.length ? colors : ['#ffffff'];
  const padded = [];
  for (let i = 0; i < MAX_COLORS; i++) {
    const hex = filled[i] ?? filled[filled.length - 1];
    const c = new Color(hex);
    padded.push([c.r, c.g, c.b]);
  }
  return padded;
};

export default function Strands({
  colors = ['#FF4242', '#7C3AED', '#06B6D4', '#EAB308'],
  count = 3,
  speed = 0.5,
  amplitude = 1,
  waviness = 1,
  thickness = 0.7,
  glow = 2.6,
  taper = 3,
  spread = 1,
  hueShift = 0,
  intensity = 0.6,
  saturation = 1.5,
  opacity = 1,
  scale = 1.5,
  glass = false,
  refraction = 1,
  dispersion = 1,
  glassSize = 1,
  className = '',
  style
}) {
  const propsRef = useRef({});
  propsRef.current = {
    colors,
    count,
    speed,
    amplitude,
    waviness,
    thickness,
    glow,
    taper,
    spread,
    hueShift,
    intensity,
    saturation,
    opacity,
    scale,
    glass,
    refraction,
    dispersion,
    glassSize
  };

  const ctnDom = useRef(null);

  useEffect(() => {
    const ctn = ctnDom.current;
    if (!ctn) return;

    const renderer = new Renderer({
      alpha: true,
      premultipliedAlpha: true,
      antialias: true
    });
    const gl = renderer.gl;
    gl.clearColor(0, 0, 0, 0);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.canvas.style.backgroundColor = 'transparent';

    const geometry = new Triangle(gl);
    if (geometry.attributes.uv) {
      delete geometry.attributes.uv;
    }

    const program = new Program(gl, {
      vertex: VERT,
      fragment: FRAG,
      uniforms: {
        uTime: { value: 0 },
        uResolution: { value: [ctn.offsetWidth, ctn.offsetHeight] },
        uColors: { value: buildPalette(propsRef.current.colors) },
        uColorCount: { value: Math.min(propsRef.current.colors.length, MAX_COLORS) },
        uStrandCount: { value: Math.min(propsRef.current.count, MAX_STRANDS) },
        uSpeed: { value: speed },
        uAmplitude: { value: amplitude },
        uWaviness: { value: waviness },
        uThickness: { value: thickness },
        uGlow: { value: glow },
        uTaper: { value: taper },
        uSpread: { value: spread },
        uHueShift: { value: hueShift },
        uIntensity: { value: intensity },
        uOpacity: { value: opacity },
        uScale: { value: scale },
        uSaturation: { value: saturation }
      }
    });

    const mesh = new Mesh(gl, { geometry, program });

    const renderTarget = new RenderTarget(gl, {
      width: ctn.offsetWidth,
      height: ctn.offsetHeight
    });

    const glassProgram = new Program(gl, {
      vertex: VERT,
      fragment: GLASS_FRAG,
      uniforms: {
        uScene: { value: renderTarget.texture },
        uResolution: { value: [ctn.offsetWidth, ctn.offsetHeight] },
        uRadius: { value: 0.46 * glassSize },
        uRefraction: { value: refraction },
        uDispersion: { value: dispersion }
      }
    });
    const glassMesh = new Mesh(gl, { geometry, program: glassProgram });

    ctn.appendChild(gl.canvas);

    function resize() {
      if (!ctn) return;
      const width = ctn.offsetWidth;
      const height = ctn.offsetHeight;
      renderer.setSize(width, height);
      program.uniforms.uResolution.value = [width, height];
      renderTarget.setSize(width, height);
      glassProgram.uniforms.uResolution.value = [width, height];
    }
    window.addEventListener('resize', resize);
    resize();

    let animateId = 0;
    const update = t => {
      animateId = requestAnimationFrame(update);
      const current = propsRef.current;
      program.uniforms.uTime.value = t * 0.001;
      program.uniforms.uColors.value = buildPalette(current.colors);
      program.uniforms.uColorCount.value = Math.min(current.colors.length, MAX_COLORS);
      program.uniforms.uStrandCount.value = Math.min(Math.max(Math.round(current.count), 1), MAX_STRANDS);
      program.uniforms.uSpeed.value = current.speed;
      program.uniforms.uAmplitude.value = current.amplitude;
      program.uniforms.uWaviness.value = current.waviness;
      program.uniforms.uThickness.value = current.thickness;
      program.uniforms.uGlow.value = current.glow;
      program.uniforms.uTaper.value = current.taper;
      program.uniforms.uSpread.value = current.spread;
      program.uniforms.uHueShift.value = current.hueShift;
      program.uniforms.uIntensity.value = current.intensity;
      program.uniforms.uOpacity.value = current.opacity;
      program.uniforms.uScale.value = current.scale;
      program.uniforms.uSaturation.value = current.saturation;

      if (current.glass) {
        renderer.render({ scene: mesh, target: renderTarget });
        glassProgram.uniforms.uScene.value = renderTarget.texture;
        glassProgram.uniforms.uRefraction.value = current.refraction;
        glassProgram.uniforms.uDispersion.value = current.dispersion;
        glassProgram.uniforms.uRadius.value = 0.46 * current.glassSize;
        renderer.render({ scene: glassMesh });
      } else {
        renderer.render({ scene: mesh });
      }
    };
    animateId = requestAnimationFrame(update);

    return () => {
      cancelAnimationFrame(animateId);
      window.removeEventListener('resize', resize);
      if (ctn && gl.canvas.parentNode === ctn) {
        ctn.removeChild(gl.canvas);
      }
      gl.getExtension('WEBGL_lose_context')?.loseContext();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return <div ref={ctnDom} className={`strands-container ${className}`} style={style} />;
}

```

### Component CSS
```css
.strands-container {
  position: relative;
  width: 100%;
  height: 100%;
  background: transparent;
}

.strands-container canvas {
  display: block;
  width: 100%;
  height: 100%;
}

```

### Integration Instructions
1. Install any listed dependencies.
2. Copy the component source into the appropriate directory in the project.
3. Import the CSS file alongside the component.
4. Import and render the component using the usage example above as a starting point.
5. Adjust props as needed for the specific use case — refer to the props table for all available options.
