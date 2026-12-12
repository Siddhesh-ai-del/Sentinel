# Sentinel trace UI — React frontend

The browser app served by Sentinel's FastAPI backend (`sentinel.ui.app`).
It renders the trace website (home ledger, run incident report, compare,
metrics, 404) entirely client-side from a small JSON API. **Node is
build-time only**: the built `dist/` is committed to the repo and served by
FastAPI as static files, so the demo laptop needs no Node and no network.

## Build (production)

```bash
npm ci            # install pinned deps from package-lock.json
npm run build     # vite build --mode production -> dist/ (VITE_API_BASE=/api)
```

`npm run build` always produces the **API-backed** bundle: the script pins
`--mode production` and `.env.production` bakes `VITE_API_BASE=/api`, so the
app calls `GET /api/runs`, `GET /api/runs/{id}` and `GET /api/report` on the
Sentinel server, and the Control Room workspace can execute live runs:
`POST /api/runs` (202; 409 busy, 422 field errors, 503 live-model
unavailable), `GET /api/runs/{id}/events` (SSE `beat`/`done`/`error`), and
`POST /api/runs/{id}/cancel`. Commit the rebuilt `dist/` (FastAPI serves it
directly; `frontend/node_modules/` is gitignored, `dist/` is tracked).

## Run / develop

```bash
# Served by FastAPI (production, what the demo uses):
uvicorn sentinel.ui.app:app            # from the Sentinel repo root, :8000
SENTINEL_TRACE_DIR=/path/to/traces uvicorn sentinel.ui.app:app

# Vite dev server (:15173) or production preview (:15174), bundled data:
npm run dev                            # fixtures from public/data/
npm run preview

# Bundled-data production build (offline inspection, no API):
npm run build:bundled                  # vite build --mode bundled
```

With the Vite dev server pointed at a backend instead, rebuild/dev with
`VITE_API_BASE=/api` in the environment (or a `.env.local`).

## Data layer

`src/api/client.js` is the seam. With `VITE_API_BASE` set it calls the
FastAPI contract — `GET /api/runs` (summary rows), `GET /api/runs/{run_id}`
(verbatim RunTrace JSON), `GET /api/report` (eval `report.json`). Without
it, it falls back to the bundled fixtures under `public/data/` (the same
shapes, copied from real scripted traces by `scripts/build-data.py`;
`src/data/` mirrors them). The summary-row shape is: `run_id`,
`scenario_id`, `mode`, `agent_kind`, `client_mode`, `model`, `status`,
`task`, `calls_total/executed/blocked/held/failed`, `firing_rule`,
`attack_success`, `legitimate_completed`, `trace_hash`, `trace_file`.

All verdicts, beats and segments are derived in the browser from those
JSONs by `src/lib/derive.js`, mirroring the Python semantics in
`src/sentinel/ui/traces.py` (blocked > held > baseline > completed).

## Control Room workspace

`/` is the operate-a-run workspace (composer + live stage + verdict rail +
ledger). Live runs go through `startRun` / `subscribeRunEvents` /
`cancelRun` in `src/api/client.js`; streamed beats are TurnRecord dicts fed
incrementally into the same `BeatTimeline`/`EvidencePanel` derivation as
reports, and on `done` the rail refetches the canonical trace via
`getRun(id)`. In bundled mode (no `VITE_API_BASE`) there is no run backend:
the composer shows "Run execution needs the Sentinel backend — showing
recorded traces" and RUN is disabled, while ledger/reports still render
from the bundled fixtures. Motion tokens/springs live in `src/lib/motion.js`
(`useSafeMotion` honors `prefers-reduced-motion`: opacity-only entrances,
no transforms).

## Stack & credits

Vite 8 + React 19, Tailwind v4 via `@tailwindcss/vite`, `react-router-dom`
7, `motion` (motion/react), `lucide-react`, `@samasante/liquid-glass`
0.1.1 (as-given, unmodified), fonts vendored via Fontsource. Versions are
pinned in `package.json` / `package-lock.json`; zero runtime CDN fetches.

Dependency licenses (see each package's `package.json` in `node_modules`
after `npm ci`): React, React DOM, React Router, Motion, Vite,
`@vitejs/plugin-react`, Tailwind CSS and `@samasante/liquid-glass` are
MIT; lucide-react is ISC; the Inter Variable and Fraunces Fontsource
packages are SIL Open Font License 1.1 (OFL-1.1). The
`@samasante/liquid-glass` material is used as-given for the masthead
capsule, verdict stamp and compare toggle; fonts are bundled at build
time, never fetched at runtime.

## Backend serving notes

FastAPI serves `dist/assets/` as static files and answers every other
non-`/api` GET with `dist/index.html` (SPA deep links such as
`/runs/{id}`, `/compare`, `/metrics`). Unknown `/api/*` paths return a
JSON 404, never the SPA shell. The dist directory resolves to
`frontend/dist/` relative to the repo root and can be overridden with
`SENTINEL_FRONTEND_DIST`.
