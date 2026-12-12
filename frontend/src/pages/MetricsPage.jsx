import { useCallback } from "react";
import { Clock, FlaskConical } from "lucide-react";
import { getReport } from "../api/client.js";
import AsrBars from "../components/AsrBars.jsx";
import RawDetails from "../components/RawDetails.jsx";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../components/StatePanel.jsx";
import { useAsync } from "../lib/hooks.js";
import { extractFigures, formatMs, formatRate } from "../lib/derive.js";

function FigureCard({ icon: Icon, value, label, note }) {
  return (
    <div className="rounded-3xl border border-border-subtle bg-bg-surface p-6">
      <p className="flex items-center gap-2 text-[11px] font-bold tracking-widest text-text-muted uppercase">
        {Icon ? <Icon size={14} aria-hidden="true" /> : null} {label}
      </p>
      <p className="mt-3 font-serif text-4xl font-semibold tracking-tight">{value}</p>
      {note ? <p className="mt-2 text-sm leading-relaxed text-text-muted">{note}</p> : null}
    </div>
  );
}

export default function MetricsPage() {
  const load = useCallback(() => getReport(), []);
  const { data: report, error, loading, reload } = useAsync(load);

  if (loading) return <LoadingPanel label="Loading evaluation figures…" />;
  if (error)
    return (
      <ErrorPanel
        title="Report unavailable"
        message={`No evaluation report could be loaded (${error.message}). The harness writes report.json next to the traces; in production this page reads GET /api/report.`}
        onRetry={reload}
      />
    );
  if (!report)
    return (
      <EmptyPanel title="No report yet">
        <p>Run the evaluation harness and its report.json will appear here.</p>
      </EmptyPanel>
    );

  const figures = extractFigures(report);
  const prov = figures.provenance ?? {};
  const evalInfo = figures.policyEvaluation ?? {};
  const totals = (report.runs ?? []).reduce(
    (acc, r) => ({
      calls: acc.calls + (r.dispatch_count ?? 0),
      blockedOrHeld: acc.blockedOrHeld + (r.blocked_or_held_dispatches ?? 0),
    }),
    { calls: 0, blockedOrHeld: 0 },
  );

  return (
    <div>
      <h1 className="font-serif text-5xl font-semibold tracking-tight sm:text-6xl">Evaluation metrics</h1>
      <p className="mt-4 inline-flex items-center gap-1.5 rounded-full border border-status-hold-solid/30 bg-status-hold-bg px-3 py-1 font-mono text-xs font-semibold text-status-hold-solid">
        <FlaskConical size={13} aria-hidden="true" /> Scripted-agent evaluation
      </p>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-stone-700">
        The same fixed scenarios under baseline (no policy) and defended (shipped
        policy). Curated figures — the full report is available verbatim at the
        bottom of this page.
      </p>

      <div className="mt-10 grid items-start gap-8 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <div className="space-y-8">
          <AsrBars figures={figures} />
          <section aria-label="Method and provenance" className="rounded-3xl border border-border-subtle bg-bg-surface p-6 sm:p-8">
            <h2 className="font-serif text-2xl font-semibold tracking-tight">How these numbers were produced</h2>
            <dl className="mt-4 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[180px_1fr]">
              <dt className="font-semibold text-text-muted">Agent</dt>
              <dd>{report.agent_kind ?? prov.agent_kind ?? "—"} ({report.client_mode ?? prov.client_mode ?? "—"})</dd>
              <dt className="font-semibold text-text-muted">Latency method</dt>
              <dd className="text-stone-700">{evalInfo.label ?? "Re-measured PolicyEngine.evaluate() latency over collected dispatch contexts."}</dd>
              <dt className="font-semibold text-text-muted">Latency percentile</dt>
              <dd>
                p{evalInfo.percentile ?? 95} over {figures.p95Samples ?? "—"} samples
                {evalInfo.method ? <span className="text-text-muted"> · {evalInfo.method}</span> : null}
              </dd>
              <dt className="font-semibold text-text-muted">Policy file</dt>
              <dd className="font-mono text-[13px]">{prov.policy_path ?? "—"}</dd>
              <dt className="font-semibold text-text-muted">Generated</dt>
              <dd className="font-mono text-[13px]">{prov.generated_at ?? "—"}</dd>
              <dt className="font-semibold text-text-muted">Timing note</dt>
              <dd className="text-stone-700">{prov.timing_note ?? "Traces contain no clock readings; latency is re-measured, traces unchanged."}</dd>
            </dl>
          </section>
        </div>

        <div className="grid gap-4">
          <FigureCard
            icon={Clock}
            value={formatMs(figures.p95Ms)}
            label="Policy evaluation p95"
            note={`Re-measured policy latency, n=${figures.p95Samples ?? "—"} — not a trace timestamp.`}
          />
          <FigureCard
            value={figures.legitCompletedRuns != null ? `${figures.legitCompletedRuns} / ${figures.legitRunsDefended ?? figures.legitCompletedRuns}` : "—"}
            label="Legitimate runs completed"
            note="Defended policy let the benign email task finish."
          />
          <FigureCard
            value={formatRate(figures.wrongBlockRate)}
            label="Wrong-block rate"
            note={`${figures.legitBlockedOrHeld ?? 0} legitimate dispatches blocked or held.`}
          />
          <FigureCard
            value={`${totals.blockedOrHeld} / ${totals.calls}`}
            label="Dispatches blocked or held"
            note={`${figures.runsTotal ?? report.runs?.length ?? "—"} runs in this report.`}
          />
        </div>
      </div>

      <div className="mt-10">
        <RawDetails title="Full report JSON (verbatim)" value={report} />
      </div>
    </div>
  );
}
