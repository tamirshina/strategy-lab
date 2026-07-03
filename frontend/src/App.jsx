import { useEffect, useState } from "react";
import { api } from "./api.js";
import Report from "./components/Report.jsx";

const EXAMPLES = [
  "Buy strong stocks on a dip: only when the close is above the 200-day average and RSI(2) is below 10. Exit when the close gets back above the 5-day average, with a 2×ATR stop and a 10-day time stop.",
  "Golden cross: enter when the 50-day SMA crosses above the 200-day SMA, exit when it crosses back below. Use a 3×ATR stop.",
  "Buy when RSI(2) is under 5 and price is above the 100-day average; sell above the 10-day average.",
];

// The interpreted-spec confirmation — the "check it" step. Shows what Claude
// understood (and what it dropped) before the user spends a backtest.
function SpecPreview({ parsed, capital, setCapital, onRun, onEdit, running }) {
  return (
    <section className="card preview">
      <div className="preview-head">
        <h2>Here's what I understood</h2>
        <button className="link" onClick={onEdit}>← edit strategy</button>
      </div>
      <p className="restatement">{parsed.description}</p>

      {parsed.warnings?.length > 0 && (
        <div className="warnings">
          <strong>Couldn't fully capture:</strong>
          <ul>{parsed.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </div>
      )}

      <details className="spec-json">
        <summary>View parsed spec (JSON)</summary>
        <pre>{JSON.stringify(parsed.spec, null, 2)}</pre>
      </details>

      <div className="run-row">
        <label>
          Starting capital $
          <input
            type="number"
            value={capital}
            min="100"
            step="1000"
            onChange={(e) => setCapital(Number(e.target.value))}
          />
        </label>
        <button className="primary" onClick={onRun} disabled={running}>
          {running ? "Running backtest…" : "Run backtest →"}
        </button>
      </div>
    </section>
  );
}

export default function App() {
  const [health, setHealth] = useState(null);
  const [symbols, setSymbols] = useState([]);
  const [text, setText] = useState(EXAMPLES[0]);
  const [capital, setCapital] = useState(10000);

  const [parsing, setParsing] = useState(false);
  const [running, setRunning] = useState(false);
  const [parsed, setParsed] = useState(null);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => {});
    api.symbols().then((d) => setSymbols(d.symbols)).catch(() => {});
  }, []);

  async function onCheck() {
    setError(null);
    setReport(null);
    setParsing(true);
    try {
      setParsed(await api.parse(text));
    } catch (e) {
      setError(e.message);
    } finally {
      setParsing(false);
    }
  }

  async function onRun() {
    setError(null);
    setRunning(true);
    try {
      setReport(await api.backtest(parsed.spec, capital));
    } catch (e) {
      setError(e.message);
    } finally {
      setRunning(false);
    }
  }

  function onEdit() {
    setParsed(null);
    setReport(null);
  }

  const freeTextOff = health && !health.free_text_enabled;

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Strategy Lab</h1>
          <p className="muted">Describe a strategy in plain English → check it → backtest on real data.</p>
        </div>
        <div className="symbols">
          <span className="muted">Data loaded:</span>{" "}
          {symbols.length ? symbols.join(" · ") : <em>none — fetch some first</em>}
        </div>
      </header>

      {freeTextOff && (
        <div className="banner">
          Free-text parsing is off — set <code>ANTHROPIC_API_KEY</code> and restart the API to enable it.
        </div>
      )}

      {!parsed && (
        <section className="card">
          <label className="field-label" htmlFor="strat">Your strategy</label>
          <textarea
            id="strat"
            rows="5"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. Buy when RSI(2) is below 10 and price is above the 200-day average…"
          />
          <div className="examples">
            {EXAMPLES.map((ex, i) => (
              <button key={i} className="chip-btn" onClick={() => setText(ex)}>
                Example {i + 1}
              </button>
            ))}
          </div>
          <button className="primary" onClick={onCheck} disabled={parsing || !text.trim()}>
            {parsing ? "Checking…" : "Check strategy"}
          </button>
        </section>
      )}

      {error && <div className="error">⚠ {error}</div>}

      {parsed && !report && (
        <SpecPreview
          parsed={parsed}
          capital={capital}
          setCapital={setCapital}
          onRun={onRun}
          onEdit={onEdit}
          running={running}
        />
      )}

      {parsed && (
        <div className="reparse">
          <button className="link" onClick={onEdit}>Start over with a new strategy</button>
        </div>
      )}

      {report && <div className="card"><Report report={report} /></div>}

      <footer className="foot muted">
        Paper only. A backtest edge is necessary but not sufficient — results are in-sample unless you validate out-of-sample.
      </footer>
    </div>
  );
}
