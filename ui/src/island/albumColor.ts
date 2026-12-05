/**
 * Extrae un color "vivo" de una portada de álbum y genera la paleta del fondo
 * Gradient ASCII. Todo en OKLCH para que las transiciones no pasen por grises.
 */

export type Oklch = { l: number; c: number; h: number };

// ---------- conversiones sRGB <-> OKLab <-> OKLCH ----------
const toLinear = (v: number) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
const toGamma = (v: number) => (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055);

export function rgbToOklch(r: number, g: number, b: number): Oklch {
  const R = toLinear(r / 255), G = toLinear(g / 255), B = toLinear(b / 255);
  const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B);
  const m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B);
  const s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  const c = Math.hypot(a, bb);
  let h = (Math.atan2(bb, a) * 180) / Math.PI;
  if (h < 0) h += 360;
  return { l: L, c, h };
}

export function oklchToHex({ l, c, h }: Oklch): string {
  const hr = (h * Math.PI) / 180;
  const a = c * Math.cos(hr), b = c * Math.sin(hr);
  const l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s_ = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const rgb = [
    4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
    -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
    -0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_,
  ];
  return (
    '#' +
    rgb
      .map((v) => Math.round(Math.min(1, Math.max(0, toGamma(Math.max(0, v)))) * 255))
      .map((v) => v.toString(16).padStart(2, '0'))
      .join('')
  );
}

// ---------- extracción ----------
/** Devuelve el color dominante más vibrante de la imagen, ya "avivado". */
export function extractVivid(img: CanvasImageSource): Oklch {
  const N = 48;
  const cv = document.createElement('canvas');
  cv.width = cv.height = N;
  const ctx = cv.getContext('2d', { willReadFrequently: true })!;
  ctx.drawImage(img, 0, 0, N, N);
  const d = ctx.getImageData(0, 0, N, N).data;

  // 24 cubetas de tono ponderadas por croma y por cercanía a luminosidad media.
  const bins = Array.from({ length: 24 }, () => ({ w: 0, x: 0, y: 0, l: 0 }));
  let fallback: Oklch = { l: 0.6, c: 0, h: 290 };
  let fbW = -1;
  for (let i = 0; i < d.length; i += 4) {
    if (d[i + 3] < 128) continue;
    const p = rgbToOklch(d[i], d[i + 1], d[i + 2]);
    const w = p.c * (1 - Math.abs(p.l - 0.6));
    if (w > fbW) { fbW = w; fallback = p; }
    if (p.c < 0.04) continue;
    const bin = bins[Math.floor(p.h / 15) % 24];
    const hr = (p.h * Math.PI) / 180;
    bin.w += w;
    bin.x += Math.cos(hr) * w;
    bin.y += Math.sin(hr) * w;
    bin.l += p.l * w;
  }
  const best = bins.reduce((a, b) => (b.w > a.w ? b : a));
  let base: Oklch;
  if (best.w > 0) {
    let h = (Math.atan2(best.y, best.x) * 180) / Math.PI;
    if (h < 0) h += 360;
    base = { l: best.l / best.w, c: 0.2, h };
  } else {
    base = fallback; // portada gris: usamos su tono (aunque sea débil)
  }
  return vivify(base);
}

/** Fuerza croma alto y luminosidad media para que siempre "tenga vida". */
export function vivify(p: Oklch): Oklch {
  return { l: Math.min(0.75, Math.max(0.58, p.l)), c: Math.max(0.17, Math.min(0.26, p.c)), h: p.h };
}

/** Paleta de 4 colores para GradientASCII.colors */
export function paletteFrom(p: Oklch): string[] {
  return [
    oklchToHex({ l: Math.max(0.25, p.l - 0.3), c: p.c * 0.9, h: p.h }),
    oklchToHex(p),
    oklchToHex({ l: Math.min(0.92, p.l + 0.15), c: p.c * 0.6, h: p.h }),
    oklchToHex({ l: p.l, c: p.c, h: (p.h + 20) % 360 }),
  ];
}

export function lerpOklch(a: Oklch, b: Oklch, t: number): Oklch {
  const dh = ((b.h - a.h + 540) % 360) - 180;
  return { l: a.l + (b.l - a.l) * t, c: a.c + (b.c - a.c) * t, h: (a.h + dh * t + 360) % 360 };
}

export const KOKO_VIOLET: Oklch = { l: 0.6, c: 0.17, h: 285 };

const cache = new Map<string, Oklch>();
export function vividFromUrl(url: string): Promise<Oklch> {
  const hit = cache.get(url);
  if (hit) return Promise.resolve(hit);
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      try {
        const v = extractVivid(img);
        cache.set(url, v);
        resolve(v);
      } catch {
        resolve(KOKO_VIOLET); // imagen sin CORS: no se puede leer
      }
    };
    img.onerror = () => resolve(KOKO_VIOLET);
    img.src = url;
  });
}
