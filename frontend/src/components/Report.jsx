// The backtest report: headline metric tiles, the equity curve, and the trade
// blotter. Purely presentational — takes the JSON the /api/backtest returns.
import EquityChart from "./EquityChart.jsx";

const pct = (x) => (x == null ? "—" : (x * 100).toFixed(1) + "%");
const money = (x) => (x == null ? "—" : "$" + x.toLocaleString(undefined, { maximumFractionDigits: 2 }));
const num = (x, d = 2) => (x == null ? "∞" : x.toFixed(d));

function Tile({ label, value, tone }) {
  return (
    <div className={`tile ${tone || ""}`}>
      <div className="tile-value">{value}</div>
      <div className="tile-label">{label}</div>
    </div>
  );
}

// The out-of-sample check is the number that counts; full-period metrics are
// in-sample and flatter. Tone per verdict keeps the UI honest.
const VERDICT_TONE = {
  holds: "good",
  weak: "warn",
  no_edge: "bad",
  insufficient_sample: "warn",
};

function OosPanel({ oos }) {
  const rows = [
    ["Window", (s) => `${s.start ?? "—"} → ${s.end ?? "—"}`],
    ["Trades", (s) => s.metrics.n_trades],
    ["Win rate", (s) => pct(s.metrics.win_rate)],
    ["Avg R", (s) => num(s.metrics.avg_r) + "R"],
    ["Expectancy/trade", (s) => money(s.metrics.expectancy)],
    ["Profit factor", (s) => num(s.metrics.profit_factor)],
    ["Total return", (s) => pct(s.metrics.total_return_pct)],
    ["Max drawdown", (s) => pct(s.metrics.max_drawdown_pct)],
  ];
  return (
    <>
      <h3>Out-of-sample check (train {Math.round(oos.train_frac * 100)}%, split {oos.split_date})</h3>
      <div className={`oos-verdict ${VERDICT_TONE[oos.verdict] || ""}`}>
        <strong>{oos.verdict_label}</strong>
        <ul>{oos.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th></th>
              <th className="r">Train (in-sample)</th>
              <th className="r">Validate (out-of-sample)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, get]) => (
              <tr key={label}>
                <td>{label}</td>
                <td className="r">{get(oos.train)}</td>
                <td className="r">{get(oos.validate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">
        Only the validate column counts — the train window is what the strategy
        was tuned against.
      </p>
    </>
  );
}

export default function Report({ report }) {
  const m = report.metrics;
  const edge = m.profit_factor != null && m.profit_factor > 1 && m.expectancy > 0;
  const oos = report.oos;

  return (
    <section className="report">
      <div className="report-head">
        <h2>Backtest report</h2>
        {oos ? (
          <span className={`verdict ${VERDICT_TONE[oos.verdict] || "bad"}`}>
            {oos.verdict_label}
          </span>
        ) : (
          <span className={`verdict ${edge ? "good" : "bad"}`}>
            {edge ? "Positive expectancy after costs (in-sample)" : "No defensible edge after costs"}
          </span>
        )}
      </div>
      <p className="muted">
        {report.description} &middot; tested on {report.symbols_tested?.join(", ")}
      </p>

      <div className="tiles">
        <Tile label="Trades" value={m.n_trades} />
        <Tile label="Win rate" value={pct(m.win_rate)} />
        <Tile label="Avg R" value={num(m.avg_r) + "R"} tone={m.avg_r >= 0 ? "pos" : "neg"} />
        <Tile label="Expectancy/trade" value={money(m.expectancy)} tone={m.expectancy >= 0 ? "pos" : "neg"} />
        <Tile label="Profit factor" value={num(m.profit_factor)} tone={m.profit_factor >= 1 ? "pos" : "neg"} />
        <Tile label="Total return" value={pct(m.total_return_pct)} tone={m.total_return_pct >= 0 ? "pos" : "neg"} />
        <Tile label="Max drawdown" value={pct(m.max_drawdown_pct)} tone="neg" />
        <Tile label="Final equity" value={money(m.final_equity)} />
      </div>

      <h3>Equity curve</h3>
      <EquityChart
        curve={report.equity_curve}
        startingCapital={report.starting_capital}
        splitDate={oos?.split_date}
      />

      {oos && <OosPanel oos={oos} />}
      {report.oos_note && (
        <p className="muted">Out-of-sample check skipped: {report.oos_note}</p>
      )}

      <h3>Trades ({report.trades.length})</h3>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Symbol</th><th>Entry</th><th>Exit</th><th>Days</th>
              <th className="r">Shares</th><th className="r">Entry $</th><th className="r">Exit $</th>
              <th>Reason</th><th className="r">P&amp;L</th><th className="r">R</th>
            </tr>
          </thead>
          <tbody>
            {report.trades.map((t, i) => (
              <tr key={i}>
                <td className="mono">{t.symbol}</td>
                <td>{t.entry_date}</td>
                <td>{t.exit_date}</td>
                <td>{t.bars_held}</td>
                <td className="r">{t.shares}</td>
                <td className="r">{t.entry}</td>
                <td className="r">{t.exit}</td>
                <td><span className={`chip chip-${t.reason}`}>{t.reason}</span></td>
                <td className={`r ${t.pnl >= 0 ? "pos" : "neg"}`}>{money(t.pnl)}</td>
                <td className={`r ${t.r_multiple >= 0 ? "pos" : "neg"}`}>{num(t.r_multiple)}</td>
              </tr>
            ))}
            {report.trades.length === 0 && (
              <tr><td colSpan="10" className="muted">No trades were triggered.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
