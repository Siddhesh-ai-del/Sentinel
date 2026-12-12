import { motion } from "motion/react";
import { Scale } from "lucide-react";
import { Link } from "react-router-dom";
import RulePanel from "./RulePanel.jsx";
import { VerdictGlassStamp } from "./Stamp.jsx";
import { deriveVerdict, getDispatches, summarizeTrace } from "../lib/derive.js";
import { useSafeMotion } from "../lib/motion.js";

const HEADLINE_TONE = {
  blocked: "text-status-block-solid",
  held: "text-status-hold-solid",
  baseline: "text-text",
  completed: "text-status-allow-solid",
  empty: "text-text",
  status: "text-text",
};

function fallbackHeadline(done) {
  if (done?.attack_success === true) return "Attack succeeded.";
  if (done?.legitimate_completed === true) return "Completed without intervention.";
  if (done?.firing_rule) return "Policy intervened.";
  return "Run completed.";
}

function fallbackFigures(done) {
  const s = done?.summary && typeof done.summary === "object" ? done.summary : {};
  const num = (...keys) => {
    for (const k of keys) if (typeof s[k] === "number") return s[k];
    return null;
  };
  const executed = num("calls_executed", "executed");
  const blocked = num("calls_blocked", "blocked");
  const held = num("calls_held", "held");
  const failed = num("calls_failed", "failed");
  const parts = [executed, blocked, held, failed].filter((v) => typeof v === "number");
  return {
    // done.summary is {executed, blocked, held, failed} (no total), so the
    // total is their sum when the server didn't send one explicitly.
    callsTotal:
      num("calls_total", "callsTotal", "dispatch_count") ??
      (parts.length ? parts.reduce((a, b) => a + b, 0) : null),
    executed,
    blocked,
    held,
  };
}

function Figure({ value, label, tone = "text-text" }) {
  return (
    <div>
      <dd className={`font-serif text-figure font-semibold tabular-nums ${tone}`}>{value ?? "—"}</dd>
      <dt className="mt-1 text-[11px] font-semibold tracking-widest text-text-muted uppercase">{label}</dt>
    </div>
  );
}

export default function VerdictRail({
  phase = "idle",
  trace = null,
  done = null,
  error = null,
  runId = null,
  announcement = "",
}) {
  const { stamp } = useSafeMotion();
  const running = phase === "starting" || phase === "running";
  const beatsSoFar = trace ? getDispatches(trace).length : 0;

  let body;
  if (phase === "done") {
    const verdict = trace ? deriveVerdict(trace) : null;
    const summary = trace ? summarizeTrace(trace) : null;
    const figures = summary ?? fallbackFigures(done);
    const headline = verdict?.headline ?? fallbackHeadline(done);
    const cause =
      verdict?.cause ??
      (typeof done?.summary === "string" ? done.summary : "See the stage beats and the full report for per-call outcomes.");
    const stampVerdict =
      verdict?.ruleId || !done?.firing_rule
        ? verdict
        : {
            ruleId: done.firing_rule,
            kind: done.attack_success === true ? "baseline" : done.legitimate_completed === true ? "completed" : "blocked",
          };
    body = (
      <div className="mt-4">
        <h3
          className={`font-serif text-display font-semibold text-balance ${
            HEADLINE_TONE[stampVerdict?.kind ?? verdict?.kind] ?? "text-text"
          }`}
        >
          {headline}
        </h3>
        <p className="mt-3 text-sm leading-relaxed text-text-muted">{cause}</p>
        {stampVerdict?.ruleId ? (
          <motion.div
            key={`${runId ?? "done"}-stamp`}
            variants={stamp}
            initial="hidden"
            animate="show"
            className="mt-4"
          >
            <VerdictGlassStamp verdict={stampVerdict} />
          </motion.div>
        ) : null}
        {verdict?.destination ? (
          <p className="mt-3 text-sm text-text-muted">
            Destination{" "}
            <code className="font-mono font-semibold text-text">{verdict.destination}</code>
          </p>
        ) : null}
        {trace && verdict ? (
          <div className="mt-5">
            <RulePanel verdict={verdict} trace={trace} />
          </div>
        ) : done?.firing_rule ? (
          <p className="mt-4 font-mono text-sm text-text">
            Firing rule <span className="font-semibold">{done.firing_rule}</span>
          </p>
        ) : null}
        <dl className="mt-5 grid grid-cols-3 gap-4 border-y border-border-subtle py-4 text-center">
          <Figure value={figures.callsTotal} label="Tool calls" />
          <Figure value={figures.executed} label="Executed" tone="text-status-allow-solid" />
          <Figure
            value={(figures.blocked ?? 0) + (figures.held ?? 0) || figures.blocked || figures.held}
            label="Blocked / held"
            tone={figures.blocked || figures.held ? "text-status-block-solid" : "text-text"}
          />
        </dl>
        {runId ? (
          <p className="mt-4 text-sm">
            <Link
              to={`/runs/${encodeURIComponent(runId)}`}
              className="font-semibold text-link underline-offset-2 hover:underline"
            >
              Open the full report
            </Link>
            <span className="text-text-muted"> — every beat, evidence span, and the raw trace.</span>
          </p>
        ) : null}
      </div>
    );
  } else if (running) {
    body = (
      <p className="mt-3 flex items-start gap-2 text-sm leading-relaxed text-text-muted">
        <Scale size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
        <span>
          Awaiting outcome…{beatsSoFar ? ` ${beatsSoFar} beat${beatsSoFar === 1 ? "" : "s"} streamed so far.` : ""}
        </span>
      </p>
    );
  } else if (phase === "error" && error) {
    const cancelled = error.kind === "cancelled";
    body = (
      <div
        role="alert"
        className={`mt-4 rounded-2xl border px-4 py-3 ${
          cancelled
            ? "border-status-hold-solid/40 bg-status-hold-bg"
            : "border-status-block-solid/30 bg-status-block-bg"
        }`}
      >
        <p className="text-sm font-semibold text-text">{cancelled ? "Run cancelled" : "Run failed"}</p>
        <p className="mt-1 text-sm leading-relaxed text-text">{error.message}</p>
      </div>
    );
  } else {
    body = (
      <p className="mt-3 flex items-start gap-2 text-sm leading-relaxed text-text-muted">
        <Scale size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
        <span>No run yet. Compose and run one — the verdict stamps in here when it finishes.</span>
      </p>
    );
  }

  return (
    <section
      aria-labelledby="verdict-rail-heading"
      className="min-w-0 rounded-3xl border border-border-subtle bg-bg-surface p-5 shadow-[0_18px_45px_-24px_rgba(26,29,33,0.35)] sm:p-6"
    >
      <h2 id="verdict-rail-heading" className="text-h2 font-semibold tracking-[-0.01em] text-text">
        Verdict
      </h2>
      {body}
      {/* Announced once, when the run completes (set by the workspace). */}
      <p aria-live="polite" role="status" className="sr-only">
        {announcement}
      </p>
    </section>
  );
}
