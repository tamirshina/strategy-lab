// Equity curve as a responsive inline SVG line chart. Single series, so a plain
// line with a filled area, a starting-capital baseline, and min/max/last labels
// communicates the essentials without a charting dependency.

export default function EquityChart({ curve, startingCapital, splitDate }) {
  if (!curve || curve.length < 2) {
    return <p className="muted">Not enough data points to plot an equity curve.</p>;
  }

  const W = 720;
  const H = 260;
  const PAD = { top: 16, right: 16, bottom: 24, left: 56 };
  const iw = W - PAD.left - PAD.right;
  const ih = H - PAD.top - PAD.bottom;

  const values = curve.map((p) => p.equity);
  const min = Math.min(...values, startingCapital);
  const max = Math.max(...values, startingCapital);
  const span = max - min || 1;

  const x = (i) => PAD.left + (i / (curve.length - 1)) * iw;
  const y = (v) => PAD.top + (1 - (v - min) / span) * ih;

  const line = curve.map((p, i) => `${x(i)},${y(p.equity)}`).join(" ");
  const area = `${PAD.left},${y(min)} ${line} ${PAD.left + iw},${y(min)}`;

  const last = values[values.length - 1];
  const up = last >= startingCapital;
  const stroke = up ? "var(--pos)" : "var(--neg)";

  const fmt = (v) => "$" + Math.round(v).toLocaleString();
  const baselineY = y(startingCapital);

  // Where the out-of-sample window begins, if a split date falls inside the curve.
  const splitIdx = splitDate ? curve.findIndex((p) => p.date >= splitDate) : -1;

  return (
    <svg
      className="equity-chart"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={`Equity curve ending at ${fmt(last)}`}
      preserveAspectRatio="xMidYMid meet"
    >
      {/* y-axis reference lines */}
      {[max, (max + min) / 2, min].map((v, i) => (
        <g key={i}>
          <line x1={PAD.left} y1={y(v)} x2={PAD.left + iw} y2={y(v)} className="grid" />
          <text x={PAD.left - 8} y={y(v) + 4} className="axis-label" textAnchor="end">
            {fmt(v)}
          </text>
        </g>
      ))}
      {/* starting-capital baseline */}
      <line
        x1={PAD.left}
        y1={baselineY}
        x2={PAD.left + iw}
        y2={baselineY}
        className="baseline"
      />
      <polygon points={area} fill={stroke} opacity="0.12" />
      <polyline points={line} fill="none" stroke={stroke} strokeWidth="2" />
      {splitIdx > 0 && (
        <g>
          <line
            x1={x(splitIdx)} y1={PAD.top} x2={x(splitIdx)} y2={PAD.top + ih}
            className="split-line"
          />
          <text x={x(splitIdx) - 6} y={PAD.top + 12} className="split-label" textAnchor="end">
            in-sample
          </text>
          <text x={x(splitIdx) + 6} y={PAD.top + 12} className="split-label">
            out-of-sample →
          </text>
        </g>
      )}
      <circle cx={x(curve.length - 1)} cy={y(last)} r="3.5" fill={stroke} />
    </svg>
  );
}
