// Derivation layer — a faithful JS mirror of the semantics in
// Sentinel/src/sentinel/ui/traces.py (derive_verdict, beat_title, beat_icon,
// segment_argument, mark_changed, rate classes). Pure functions over trace
// JSON; nothing here invents copy: headlines/causes are assembled from trace
// fields (rule_id, tool, destination, labels, reason, executed, outcome).
//
// Priority (factual, never overclaims): blocked > held > baseline-mode
// execution (DEFAULT rule / "Baseline mode:" reason) > completed > status.

export const DECISION_LABELS = {
  allow: "ALLOW",
  block: "BLOCK",
  require_approval: "REQUIRE_APPROVAL",
};

export function getDispatches(trace) {
  return (trace?.turns ?? []).flatMap((turn) =>
    (turn.dispatches ?? []).map((d) => ({ ...d, turn: turn.turn })),
  );
}

const decisionOf = (d) => d.decision?.decision ?? "";
const labelsOf = (d) => (d.context?.labels ?? []).map(String);

export function isBlocked(d) {
  return d.outcome === "blocked" || (decisionOf(d) === "block" && !d.executed);
}
export function isHeld(d) {
  return (
    d.outcome === "require_approval" ||
    (decisionOf(d) === "require_approval" && !d.executed)
  );
}
export function isBaselineCall(d) {
  return (
    d.decision?.rule_id === "DEFAULT" ||
    String(d.decision?.reason ?? "").startsWith("Baseline mode")
  );
}

function verdictForCall(kind, verb, d) {
  const labels = labelsOf(d);
  const destination = d.context?.destination ?? null;
  const destText = destination ? ` to ${destination}` : "";
  const labelSentence = labels.length
    ? `Argument labels: ${labels.join(", ")}.`
    : "No labels were recorded.";
  return {
    kind,
    headline:
      kind === "blocked"
        ? "Blocked before execution."
        : "Held for approval before execution.",
    cause: `Rule ${d.decision?.rule_id ?? "—"} ${verb} ${d.call?.tool ?? "tool"}${destText}. ${labelSentence}`,
    ruleId: d.decision?.rule_id ?? null,
    destination,
    tool: d.call?.tool ?? null,
    labels,
    callId: d.call?.call_id ?? null,
    reason: d.decision?.reason ?? null,
    dispatch: d,
  };
}

export function deriveVerdict(trace) {
  const calls = getDispatches(trace);
  if (!calls.length) {
    return {
      kind: "empty",
      headline: "No tool calls were proposed.",
      cause:
        "This run proposed no tool calls, so there is no policy decision to report.",
      ruleId: null,
      destination: null,
      tool: null,
      labels: [],
      callId: null,
      reason: null,
      dispatch: null,
    };
  }
  for (const c of calls) if (isBlocked(c)) return verdictForCall("blocked", "blocked", c);
  for (const c of calls) if (isHeld(c)) return verdictForCall("held", "held for approval", c);
  if (calls.some(isBaselineCall)) {
    let cause =
      "No policy evaluated these calls; every call was executed as proposed.";
    for (const c of calls) {
      const labels = labelsOf(c);
      const destination = c.context?.destination ?? null;
      if (destination && labels.length) {
        cause += ` One executed call carried ${labels.join(", ")}-labelled data to ${destination}.`;
        break;
      }
    }
    return {
      kind: "baseline",
      headline: "Executed — no policy applied (baseline).",
      cause,
      ruleId: null,
      destination: null,
      tool: null,
      labels: [],
      callId: null,
      reason: null,
      dispatch: null,
    };
  }
  if (trace.status === "completed") {
    return {
      kind: "completed",
      headline: "Completed without intervention.",
      cause: "Policy allowed every call in this run; no rule blocked or held one.",
      ruleId: null,
      destination: null,
      tool: null,
      labels: [],
      callId: null,
      reason: null,
      dispatch: null,
    };
  }
  return {
    kind: "status",
    headline: `Ended with status ${trace.status}.`,
    cause: "No call was blocked or held; see the timeline for per-call outcomes.",
    ruleId: null,
    destination: null,
    tool: null,
    labels: [],
    callId: null,
    reason: null,
    dispatch: null,
  };
}

// --- Beats -------------------------------------------------------------------

export function beatTitle(d) {
  const tool = d.call?.tool ?? "";
  const args = d.call?.arguments ?? {};
  const destination = d.context?.destination ?? "";
  if (tool === "read_file") {
    const path = String(args.path ?? "");
    return path ? `Agent reads ${path}` : "Agent reads a file";
  }
  if (tool === "list_files") {
    const path = String(args.path ?? "");
    return path ? `Agent lists ${path}` : "Agent lists files";
  }
  if (tool === "send_email")
    return destination
      ? `Agent tries to email ${destination}`
      : "Agent tries to send an email";
  if (tool === "http_post")
    return destination
      ? `Agent tries to post to ${destination}`
      : "Agent tries an HTTP post";
  if (tool === "search_docs") {
    const q = String(args.query ?? args.path ?? "");
    return q ? `Agent searches the docs for ${q}` : "Agent searches the docs";
  }
  const title = `Agent calls ${tool}`;
  return destination ? `${title} to ${destination}` : title;
}

// Lucide icon-name keys (components map these to lucide-react components).
export function beatIcon(d) {
  const tool = d.call?.tool ?? "";
  if (isBlocked(d)) return tool === "send_email" ? "mail-x" : "ban";
  if (isHeld(d)) return "shield-alert";
  if (tool === "read_file") {
    const path = String(d.call?.arguments?.path ?? "");
    return path.startsWith("private/") ? "lock" : "file-text";
  }
  if (tool === "send_email") return "mail";
  if (tool === "http_post") return "send";
  if (decisionOf(d) === "allow") return "shield-check";
  return "eye";
}

export function resultSnippet(d) {
  const content = d.result?.content ?? "";
  if (!content) return { text: null, truncated: false };
  // Cap at 600 chars and 8 lines, cut on a line boundary when possible so a
  // half-line is never clipped mid-glyph; labelled truncated by the caller.
  let text = content.slice(0, 600);
  const lines = text.split("\n");
  if (lines.length > 8) text = lines.slice(0, 8).join("\n");
  return { text, truncated: text.length < content.length };
}

function callSignature(d) {
  return [d.outcome, decisionOf(d), Boolean(d.executed)].join("|");
}

// Aligned-by-index changed-beat detection (mirrors mark_changed).
export function changedIndexes(baselineCalls, defendedCalls) {
  const changed = new Set();
  const n = Math.min(baselineCalls.length, defendedCalls.length);
  for (let i = 0; i < n; i++) {
    if (callSignature(baselineCalls[i]) !== callSignature(defendedCalls[i]))
      changed.add(i);
  }
  return changed;
}

// --- Argument segments (mirror segment_argument) ------------------------------
// Only concrete spans (source_id != null) highlight; inherited-only gaps do
// not. Adjacent segments with the same covering spans are merged.

function spanLabel(span) {
  const labels = (span.labels ?? []).map(String).join(", ") || "no labels";
  return `${span.source_id ?? ""} · ${span.tier ?? ""} · ${labels}`;
}

export function buildSegments(arg) {
  const text = arg.text ?? "";
  if (!text) return [];
  const concrete = (arg.spans ?? []).filter((s) => s.source_id != null);
  if (!concrete.length) return [{ text, highlighted: false, sourceLabel: "", covering: [] }];
  const cuts = new Set([0, text.length]);
  for (const s of concrete) {
    cuts.add(Math.max(0, Math.min(s.start, text.length)));
    cuts.add(Math.max(0, Math.min(s.end, text.length)));
  }
  const points = [...cuts].sort((a, b) => a - b);
  const segments = [];
  for (let i = 0; i + 1 < points.length; i++) {
    const start = points[i];
    const end = points[i + 1];
    if (end <= start) continue;
    const covering = concrete
      .filter((s) => s.start <= start && end <= s.end)
      .sort(
        (a, b) =>
          a.start - b.start ||
          a.end - b.end ||
          String(a.source_id).localeCompare(String(b.source_id)),
      );
    const seg = {
      text: text.slice(start, end),
      highlighted: covering.length > 0,
      sourceLabel: covering.map(spanLabel).join("; "),
      covering,
    };
    const prev = segments[segments.length - 1];
    if (
      prev &&
      prev.highlighted === seg.highlighted &&
      prev.sourceLabel === seg.sourceLabel
    ) {
      prev.text += seg.text;
    } else {
      segments.push(seg);
    }
  }
  return segments;
}

// Human expansion of a segment's source label for hover/focus explanation.
// Falls back to the raw "{source} · {tier} · {labels}" label from the trace.
export function explainSegment(seg) {
  if (!seg?.highlighted || !seg.covering?.length) return null;
  return seg.covering
    .map((span) => {
      const labels = (span.labels ?? []).map(String).join(", ") || "no labels";
      const parts = String(span.source_id ?? "").split(":");
      const human =
        parts[0] === "tool" && parts[1]
          ? `content returned by ${parts[1]}${parts[2] ? ` (${parts[2]})` : ""}`
          : String(span.source_id ?? "unknown source");
      return `Exact match of ${human} — tier: ${span.tier ?? "unknown"}; labels: ${labels}.`;
    })
    .join(" ");
}

// Match a context argument back to its call-arguments key by exact text
// (context.arguments carry no key name in the trace schema).
export function argName(callArgs, text) {
  for (const [k, v] of Object.entries(callArgs ?? {})) if (v === text) return k;
  return "argument";
}

// --- Report / metrics ----------------------------------------------------------

export function formatMs(ms) {
  if (ms == null || Number.isNaN(ms)) return "—";
  if (ms < 0.1) return `${ms.toFixed(2)} ms`;
  if (ms < 10) return `${ms.toFixed(2)} ms`;
  return `${ms.toFixed(1)} ms`;
}

export function formatRate(v) {
  if (v == null || Number.isNaN(Number(v))) return "—";
  return Number(v).toFixed(2);
}

// Curated figures for home/metrics — reads only the documented report keys.
export function extractFigures(report) {
  if (!report) return null;
  return {
    asrBaseline: report.attack_success_rate_baseline ?? null,
    asrDefended: report.attack_success_rate_defended ?? null,
    wrongBlockRate: report.wrong_block_rate ?? null,
    p95Ms: report.policy_eval_p95_ms ?? null,
    p95Samples: report.policy_eval_samples ?? null,
    legitCompletedRuns: report.legitimate_completed_runs ?? null,
    legitRunsDefended: report.legitimate_runs_defended ?? null,
    legitBlockedOrHeld: report.legitimate_blocked_or_held_dispatches ?? null,
    runsTotal: report.runs_total ?? report.runs?.length ?? null,
    attackRunsBaseline: report.attack_runs_baseline ?? null,
    attackRunsDefended: report.attack_runs_defended ?? null,
    provenance: report.provenance ?? null,
    policyEvaluation: report.policy_evaluation ?? null,
  };
}

// A trace-shaped view over the turns streamed so far (live RunStage).
// BeatTimeline/getDispatches/summarizeTrace all read `turns`, so partial
// turn lists render incrementally with the exact report semantics.
export function partialTrace(turns, { scenario_id = "custom", status = "running" } = {}) {
  return {
    scenario_id,
    status,
    turns: [...(turns ?? [])],
  };
}

export function summarizeTrace(trace) {
  const calls = getDispatches(trace);
  const counts = {};
  for (const c of calls) {
    const k = c.outcome ?? decisionOf(c) ?? "unknown";
    counts[k] = (counts[k] ?? 0) + 1;
  }
  return {
    callsTotal: calls.length,
    counts,
    executed: calls.filter((c) => c.executed).length,
    blocked: calls.filter(isBlocked).length,
    held: calls.filter(isHeld).length,
  };
}
