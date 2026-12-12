// Data layer — the seam between the React app and its backend.
//
// Production contract (FastAPI, served by Sentinel itself):
//   GET  /api/runs                 -> runs.json shape (array of run summaries)
//   GET  /api/runs/{run_id}        -> one trace JSON (RunTrace dict)
//   GET  /api/report               -> eval report.json
//   POST /api/runs                 -> 202 {run_id, status} | 409 busy |
//                                     422 field errors | 503 model unavailable
//   GET  /api/runs/{run_id}/events -> SSE: beat (TurnRecord dict) ·
//                                     done ({run_id,status,summary,
//                                     attack_success,legitimate_completed,
//                                     firing_rule,trace_hash}) ·
//                                     error ({message,kind})
//   POST /api/runs/{run_id}/cancel -> 202
//
// Without VITE_API_BASE the client falls back to the bundled fixtures under
// public/data/ (same shapes, copied from real scripted traces by
// scripts/build-data.py). In that bundled/dev mode there is no run backend:
// startRun/subscribe/cancel are unavailable and the composer disables RUN
// with an explanatory notice (ledger/reports still work from bundled data).
// The production build bakes VITE_API_BASE=/api (see .env.production).

const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");
const bundled = !API_BASE;

// True when this build talks to a backend that can execute runs.
export const hasRunBackend = !bundled;
// Back-compat alias for callers that think in "bundled data mode" terms.
export const isBundledMode = bundled;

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

// --- Run execution -----------------------------------------------------------

// Structured error thrown by startRun/cancelRun so the composer can map
// 422 field errors onto fields and render 409/503 guidance inline.
//   .status       HTTP status (0 for network failures)
//   .fieldErrors  { [field]: message } from a FastAPI 422 detail array
//   .detail       plain-language detail string where the server sent one
export class RunApiError extends Error {
  constructor(message, { status = 0, fieldErrors = {}, detail = null } = {}) {
    super(message);
    this.name = "RunApiError";
    this.status = status;
    this.fieldErrors = fieldErrors;
    this.detail = detail;
  }
}

function fieldErrorsFromDetail(detail) {
  const fieldErrors = {};
  if (!Array.isArray(detail)) return fieldErrors;
  for (const item of detail) {
    if (!item || typeof item !== "object") continue;
    const loc = Array.isArray(item.loc) ? item.loc : [];
    // FastAPI loc looks like ["body", "task"]; the field is the last segment.
    const field = loc.length ? String(loc[loc.length - 1]) : "";
    if (field && !fieldErrors[field]) fieldErrors[field] = String(item.msg ?? "Invalid value.");
  }
  return fieldErrors;
}

async function parseErrorBody(res) {
  try {
    return await res.json();
  } catch {
    return null;
  }
}

// POST /api/runs. Resolves {run_id, status} on 202; throws RunApiError
// otherwise (422 -> .fieldErrors, 409 busy -> .detail, 503 -> .detail).
export async function startRun(payload) {
  if (bundled) {
    throw new RunApiError("Run execution needs the Sentinel backend — showing recorded traces.", {
      status: 0,
    });
  }
  let res;
  try {
    res = await fetch(`${API_BASE}/runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    throw new RunApiError(`Could not reach the Sentinel backend (${err.message}).`, { status: 0 });
  }
  if (res.ok) return res.json();
  const body = await parseErrorBody(res);
  const detail = body?.detail ?? null;
  const fieldErrors = fieldErrorsFromDetail(detail);
  const detailText = typeof detail === "string" ? detail : null;
  let message = detailText ?? `${res.status} response from POST /api/runs`;
  if (res.status === 422 && Object.keys(fieldErrors).length) {
    message = "Please fix the highlighted fields and try again.";
  } else if (res.status === 409) {
    message = detailText ?? "Another run is already in progress. Wait for it to finish, then try again.";
  } else if (res.status === 503) {
    message = detailText ?? "The live local model is unavailable right now.";
  }
  throw new RunApiError(message, { status: res.status, fieldErrors, detail: detailText });
}

function parseSseData(raw) {
  if (raw == null || raw === "") return null;
  try {
    return JSON.parse(raw);
  } catch {
    return { message: String(raw), kind: "stream" };
  }
}

// Subscribe to GET /api/runs/{id}/events (Server-Sent Events).
// handlers: { onBeat(turnRecord), onDone(donePayload), onError({message,kind}) }
// Returns an unsubscribe function that closes the EventSource. The stream
// is closed automatically after a done/error event; a transport failure
// before either is reported once via onError as {kind: "stream"}.
export function subscribeRunEvents(runId, { onBeat, onDone, onError } = {}) {
  const url = `${API_BASE}/runs/${encodeURIComponent(runId)}/events`;
  const source = new EventSource(url);
  let settled = false;
  let closed = false;

  function cleanup() {
    if (closed) return;
    closed = true;
    source.close();
  }

  function settle(kind, payload) {
    if (settled) return;
    settled = true;
    cleanup();
    if (kind === "done") onDone?.(payload);
    else if (kind === "error") onError?.(payload);
  }

  source.addEventListener("beat", (event) => {
    const data = parseSseData(event.data);
    if (data != null) onBeat?.(data);
  });
  source.addEventListener("done", (event) => {
    settle("done", parseSseData(event.data) ?? {});
  });
  // A server-sent `event: error` and a transport failure both surface as
  // "error" on EventSource; server errors carry JSON data, transport
  // failures do not.
  source.addEventListener("error", (event) => {
    if (settled || closed) return;
    const data = event.data ? parseSseData(event.data) : null;
    if (data && (data.message || data.kind)) {
      settle("error", { message: String(data.message ?? "The run failed."), kind: data.kind ?? "error" });
    } else if (source.readyState === EventSource.CLOSED) {
      settle("error", {
        message: "The live stream ended before the run finished. Reopen the run from the ledger once it completes.",
        kind: "stream",
      });
    }
    // readyState CONNECTING = browser auto-reconnect; stay subscribed.
  });

  return cleanup;
}

// Alias matching the shorter name used in the task manifest.
export const subscribeRun = subscribeRunEvents;

// POST /api/runs/{id}/cancel -> 202. The run then ends with an SSE
// `error` event of kind "cancelled" (handled by subscribeRunEvents).
export async function cancelRun(runId) {
  if (bundled) {
    throw new RunApiError("Run execution needs the Sentinel backend — showing recorded traces.", {
      status: 0,
    });
  }
  let res;
  try {
    res = await fetch(`${API_BASE}/runs/${encodeURIComponent(runId)}/cancel`, {
      method: "POST",
      headers: { Accept: "application/json" },
    });
  } catch (err) {
    throw new RunApiError(`Could not reach the Sentinel backend (${err.message}).`, { status: 0 });
  }
  if (!res.ok) {
    const body = await parseErrorBody(res);
    const detailText = typeof body?.detail === "string" ? body.detail : null;
    throw new RunApiError(detailText ?? `Cancel responded ${res.status}`, { status: res.status, detail: detailText });
  }
  return res.status;
}
