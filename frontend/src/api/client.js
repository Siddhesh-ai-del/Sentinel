// Data layer — the seam between the React app and its backend.
//
// Intended production contract (FastAPI, served by Sentinel itself):
//   GET /api/runs            -> runs.json shape (array of run summaries)
//   GET /api/runs/{run_id}   -> one trace JSON (RunTrace dict, as written by
//                               `sentinel run --trace-out`)
//   GET /api/report          -> eval report.json
//
// In this sandbox no API exists, so by default the client fetches the SAME
// shapes from bundled files under public/data/ (copied from real scripted
// traces by scripts/build-data.py):
//   GET /data/runs.json
//   GET /data/{run_id}.json
//   GET /data/report.json
//
// The production build bakes VITE_API_BASE=/api (see .env.production, loaded
// by the default `npm run build`), so the paths below are then the FastAPI
// ones. `npm run build:bundled` / `npm run dev` keep the bundled-data mode.

const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");
const bundled = !API_BASE;

async function fetchJson(path) {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  if (!res.ok) throw new Error(`${path} responded ${res.status}`);
  return res.json();
}

export function listRuns() {
  return fetchJson(bundled ? "/data/runs.json" : `${API_BASE}/runs`);
}

export function getRun(runId) {
  return fetchJson(
    bundled ? `/data/${encodeURIComponent(runId)}.json` : `${API_BASE}/runs/${encodeURIComponent(runId)}`,
  );
}

export function getReport() {
  return fetchJson(bundled ? "/data/report.json" : `${API_BASE}/report`);
}
