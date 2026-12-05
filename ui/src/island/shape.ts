/**
 * Contorno de la isla "enganchada" al borde superior: borde de arriba recto,
 * hombros cóncavos que se funden con el borde y esquinas inferiores redondeadas.
 *
 *   ‾‾\                    /‾‾      <- hombros cóncavos (radio `shoulder`)
 *      |                  |
 *       \________________/          <- radio inferior `r`
 *
 * El ancho total es w + 2·shoulder; `w` es el ancho del cuerpo.
 */
export const SHOULDER = 12;

export function islandPath(w: number, h: number, shoulder = SHOULDER): string {
  const s = shoulder;
  const r = Math.min(22, h / 2, w / 2);
  const W = w + 2 * s;
  const f = (n: number) => n.toFixed(2);
  return [
    `M0 0`,
    `H${f(W)}`,
    `Q${f(W - s)} 0 ${f(W - s)} ${f(s)}`,
    `V${f(Math.max(s, h - r))}`,
    `Q${f(W - s)} ${f(h)} ${f(W - s - r)} ${f(h)}`,
    `H${f(s + r)}`,
    `Q${f(s)} ${f(h)} ${f(s)} ${f(Math.max(s, h - r))}`,
    `V${f(s)}`,
    `Q${f(s)} 0 0 0`,
    'Z',
  ].join(' ');
}
