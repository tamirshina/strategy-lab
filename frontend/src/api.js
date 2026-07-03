// Thin client for the FastAPI backend. All calls go through the Vite proxy
// (/api -> :8000) in dev. A non-2xx response carries a FastAPI `detail` string
// we surface directly to the user.

async function request(path, options) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return body;
}

export const api = {
  health: () => request("/api/health"),
  symbols: () => request("/api/symbols"),
  parse: (text) =>
    request("/api/strategy/parse", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
  backtest: (spec, capital, symbols) =>
    request("/api/backtest", {
      method: "POST",
      body: JSON.stringify({ spec, capital, symbols: symbols || null }),
    }),
  fetchData: (symbols, period) =>
    request("/api/data/fetch", {
      method: "POST",
      body: JSON.stringify({ symbols, period }),
    }),
};
