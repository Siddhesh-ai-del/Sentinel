import { AnimatePresence, motion } from "motion/react";
import { CheckCircle2, Play, RotateCcw, Square } from "lucide-react";
import { Link } from "react-router-dom";
import BeatTimeline from "./BeatTimeline.jsx";
import { getDispatches } from "../lib/derive.js";
import { useSafeMotion } from "../lib/motion.js";

function SkeletonBeats() {
  return (
    <div>
      <p role="status" className="text-sm font-medium text-text-muted">
        Running… waiting for the first beat.
      </p>
      <div aria-hidden="true" className="mt-4 space-y-4">
        {[0, 1, 2].map((i) => (
          <div key={i} className="rounded-3xl border border-border-subtle bg-bg-surface p-5 sm:p-6">
            <div className="flex items-center gap-4">
              <div className="h-12 w-12 shrink-0 animate-pulse rounded-full bg-bg-subtle" />
              <div className="min-w-0 flex-1 space-y-2">
                <div className="h-3 w-40 max-w-full animate-pulse rounded bg-bg-subtle" />
                <div className="h-5 w-64 max-w-full animate-pulse rounded bg-bg-subtle" />
              </div>
              <div className="hidden h-7 w-28 animate-pulse rounded-full bg-bg-subtle sm:block" />
            </div>
            <div className="mt-5 space-y-2">
              <div className="h-3 w-full animate-pulse rounded bg-bg-subtle" />
              <div className="h-3 w-5/6 animate-pulse rounded bg-bg-subtle" />
              <div className="h-3 w-3/5 animate-pulse rounded bg-bg-subtle" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function StageEmpty() {
  return (
    <div className="rounded-3xl border border-dashed border-border-subtle bg-bg-surface px-6 py-14 text-center">
      <span
        aria-hidden="true"
        className="mx-auto flex h-14 w-14 items-center justify-center rounded-full border-2 border-border-subtle bg-bg-subtle text-text-muted"
      >
        <Play size={22} />
      </span>
      <p className="mt-4 font-serif text-2xl font-semibold text-text">Compose a run to watch it here</p>
      <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-text-muted">
        Pick a preset or write your own task, email text, and destination, then run it — each
        agent beat streams in here as it happens.
      </p>
    </div>
  );
}

export default function RunStage({
  phase = "idle",
  trace = null,
  error = null,
  runId = null,
  runSeq = 0,
  cancelling = false,
  headingRef = null,
  onCancel,
  onRetry,
}) {
  const { panel } = useSafeMotion();
  const running = phase === "starting" || phase === "running";
  const dispatchCount = trace ? getDispatches(trace).length : 0;
  const showSkeleton = phase === "starting" || (phase === "running" && dispatchCount === 0);
  const cancelled = phase === "error" && error?.kind === "cancelled";

  const statusText =
    phase === "starting" || phase === "running"
      ? "Running…"
      : phase === "done"
        ? "Completed"
        : phase === "error"
          ? cancelled
            ? "Cancelled"
            : "Failed"
          : "Idle";

  return (
    <section
      aria-labelledby="run-stage-heading"
      className="min-w-0 rounded-3xl border border-border-subtle bg-bg-surface/60 p-5 shadow-[0_18px_45px_-24px_rgba(26,29,33,0.35)] sm:p-6"
    >
      <div className="flex flex-wrap items-center gap-3">
        <h2
          id="run-stage-heading"
          ref={headingRef}
          tabIndex={-1}
          className="font-serif text-2xl font-semibold tracking-tight text-text"
        >
          Run stage
        </h2>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-[11px] font-bold tracking-widest uppercase ${
            running
              ? "border-status-hold-solid/40 bg-status-hold-bg text-status-hold-solid"
              : phase === "done"
                ? "border-status-allow-solid/40 bg-status-allow-bg text-status-allow-solid"
                : phase === "error"
                  ? "border-status-block-solid/40 bg-status-block-bg text-status-block-solid"
                  : "border-border-subtle bg-bg-surface text-text-muted"
          }`}
        >
          {running ? (
            <span aria-hidden="true" className="h-2 w-2 animate-pulse rounded-full bg-status-hold-solid" />
          ) : null}
          {statusText}
        </span>
        <span className="ml-auto" />
        {running && runId ? (
          <button
            type="button"
            onClick={onCancel}
            disabled={cancelling}
            className="no-print inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-bg-surface px-4 py-2 text-sm font-semibold text-text transition-colors hover:border-text-muted disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Square size={13} aria-hidden="true" />
            {cancelling ? "Cancelling…" : "Cancel run"}
          </button>
        ) : null}
      </div>

      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={`run-${runSeq}`}
          variants={panel}
          initial="hidden"
          animate="show"
          exit="exit"
          className="mt-5"
        >
          {phase === "idle" ? (
            <StageEmpty />
          ) : (
            <>
              {showSkeleton ? <SkeletonBeats /> : null}
              {dispatchCount > 0 ? (
                <BeatTimeline
                  trace={trace}
                  headingId="stage-beats-heading"
                  headingLevel="h3"
                  headingText={phase === "done" ? "What happened" : "Live beats"}
                  headingClassName="font-serif text-2xl font-semibold tracking-tight"
                />
              ) : null}

              {phase === "done" ? (
                <div className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-status-allow-solid/30 bg-status-allow-bg px-4 py-3 text-sm text-text">
                  <span className="inline-flex items-center gap-2 font-semibold text-status-allow-solid">
                    <CheckCircle2 size={16} aria-hidden="true" /> Run completed
                  </span>
                  <span className="text-text-muted">The verdict is stamped in the rail.</span>
                  {runId ? (
                    <Link
                      to={`/runs/${encodeURIComponent(runId)}`}
                      className="ml-auto font-semibold text-link underline-offset-2 hover:underline"
                    >
                      Open full report
                    </Link>
                  ) : null}
                </div>
              ) : null}

              {phase === "error" && error ? (
                <div
                  role="alert"
                  className={`rounded-2xl border px-5 py-4 ${
                    cancelled
                      ? "border-status-hold-solid/40 bg-status-hold-bg"
                      : "border-status-block-solid/30 bg-status-block-bg"
                  } ${dispatchCount > 0 ? "mt-6" : ""}`}
                >
                  <h3 className="text-base font-semibold text-text">
                    {cancelled ? "Run cancelled" : "Run failed"}
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-text">{error.message}</p>
                  <p className="mt-1 text-sm leading-relaxed text-text-muted">
                    {cancelled
                      ? "No trace was saved for this cancelled run. Your composer inputs are unchanged."
                      : "Your composer inputs are unchanged — fix the problem and run again."}
                  </p>
                  <button
                    type="button"
                    onClick={onRetry}
                    className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-bg-surface px-4 py-2 text-sm font-semibold text-text transition-colors hover:border-text-muted"
                  >
                    <RotateCcw size={14} aria-hidden="true" /> Run again
                  </button>
                </div>
              ) : null}
            </>
          )}
        </motion.div>
      </AnimatePresence>
    </section>
  );
}
