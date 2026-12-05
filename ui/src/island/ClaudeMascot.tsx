/**
 * Claude Code's little mascot (pixel art in Claude's orange).
 * Shown in place of Koko's eyes while a Claude Code task is running:
 * walks (alternating legs), bobs and blinks. Pure CSS (no JS per frame).
 */
export function ClaudeMascot({ size = 1, working = true }: { size?: number; working?: boolean }) {
  const px = 2 * size; // size of each "pixel"
  // 11x8 grid: 1 = body, 2 = eye, 3 = leg A, 4 = leg B
  const rows = [
    '00111111100',
    '01111111110',
    '11211111211',
    '11211111211',
    '11111111111',
    '01111111110',
    '00303404030',
    '00303404030',
  ];
  const rects: JSX.Element[] = [];
  rows.forEach((r, y) =>
    [...r].forEach((c, x) => {
      if (c === '0') return;
      const cls = c === '2' ? 'cm-eye' : c === '3' ? 'cm-leg-a' : c === '4' ? 'cm-leg-b' : 'cm-body';
      rects.push(<rect key={`${x}-${y}`} className={cls} x={x * px} y={y * px} width={px} height={px} />);
    }),
  );
  return (
    <svg className="claude-mascot" data-working={working || undefined} width={11 * px} height={8 * px}
      viewBox={`0 0 ${11 * px} ${8 * px}`} role="img" aria-label="Claude Code trabajando" shapeRendering="crispEdges">
      <g className="cm-bob">{rects}</g>
    </svg>
  );
}
