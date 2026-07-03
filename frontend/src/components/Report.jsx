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

export default function Report({ report }) {
  const m = report.metrics;
  const edge = m.profit_factor != null && m.profit_factor > 1 && m.expectancy > 0;

  return (
    <section className="report">
      <div className="report-head">
        <h2>Backtest report</h2>
        <span className={`verdict ${edge ? "good" : "bad"}`}>
          {edge ? "Positive expectancy after costs" : "No defensible edge after costs"}
        </span>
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
      <EquityChart curve={report.equity_curve} startingCapital={report.starting_capital} />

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
