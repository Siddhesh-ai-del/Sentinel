import { useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { getRun } from "../api/client.js";
import BeatTimeline from "../components/BeatTimeline.jsx";
import LabelChips from "../components/LabelChips.jsx";
import RawDetails from "../components/RawDetails.jsx";
import RulePanel from "../components/RulePanel.jsx";
import { ErrorPanel, LoadingPanel } from "../components/StatePanel.jsx";
import VerdictHero from "../components/VerdictHero.jsx";
import { useAsync } from "../lib/hooks.js";
import { deriveVerdict, summarizeTrace } from "../lib/derive.js";

function MetaRow({ k, children }) {
  return (
    <>
      <dt className="font-semibold text-muted">{k}</dt>
      <dd className="text-ink">{children}</dd>
    </>
  );
}

export default function RunPage() {
  const { runId } = useParams();
  const load = useCallback(() => getRun(runId), [runId]);
  const { data: trace, error, loading, reload } = useAsync(load);

  if (loading) return <LoadingPanel label="Loading incident report…" />;
  if (error || !trace)
    return (
      <ErrorPanel
        title="Run not found"
        message={`No trace could be loaded for “${runId}” (${error?.message ?? "empty response"}). In production this is GET /api/runs/${runId}.`}
        onRetry={reload}
      />
    );

  const verdict = deriveVerdict(trace);
  const summary = summarizeTrace(trace);
  const modeLabel =
    verdict.kind === "baseline" ? "baseline" : verdict.kind === "blocked" || verdict.kind === "held" ? "defended" : verdict.kind === "completed" ? "defended" : "—";

  return (
    <div>
      <p className="mb-6 flex flex-wrap items-center gap-2 text-sm text-muted">
        <Link to="/" className="inline-flex items-center gap-1.5 font-medium text-link underline-offset-2 hover:underline">
          <ArrowLeft size={15} aria-hidden="true" /> All runs
        </Link>
        <span aria-hidden="true">›</span>
        <span className="font-mono">{trace.scenario_id}</span>
        <span aria-hidden="true">›</span>
        <span>Incident report</span>
      </p>

      <div className="grid items-start gap-10 xl:grid-cols-[470px_minmax(0,1fr)]">
        {/* Sticky verdict rail */}
        <aside className="space-y-7 xl:sticky xl:top-24" aria-labelledby="verdict-heading">
          <div>
            <p className="font-mono text-[11px] font-bold tracking-[0.18em] text-muted uppercase">
              Incident report · {trace.scenario_id} · {modeLabel}
            </p>
            <div className="mt-4">
              <VerdictHero verdict={verdict} />
            </div>
            {verdict.destination ? (
              <p className="mt-4 text-sm text-stone-600">
                Destination{" "}
                <code className="font-mono font-semibold text-ink">{verdict.destination}</code>
              </p>
            ) : null}
            {verdict.labels?.length ? (
              <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-stone-600">
                Argument labels <LabelChips labels={verdict.labels} />
              </p>
            ) : null}
          </div>

          <RulePanel verdict={verdict} trace={trace} />

          <dl className="grid grid-cols-3 gap-4 border-y border-hairline py-5 text-center">
            <div>
              <dd className="font-serif text-3xl font-semibold">{summary.callsTotal}</dd>
              <dt className="mt-1 text-[11px] font-semibold tracking-widest text-muted uppercase">Tool calls</dt>
            </div>
            <div>
              <dd className="font-serif text-3xl font-semibold text-allow-ink">{summary.executed}</dd>
              <dt className="mt-1 text-[11px] font-semibold tracking-widest text-muted uppercase">Executed</dt>
            </div>
            <div>
              <dd className={`font-serif text-3xl font-semibold ${summary.blocked || summary.held ? "text-block-ink" : ""}`}>
                {summary.blocked + summary.held}
              </dd>
              <dt className="mt-1 text-[11px] font-semibold tracking-widest text-muted uppercase">
                Blocked / held
              </dt>
            </div>
          </dl>

          <section aria-label="Run details">
            <h2 className="text-[11px] font-bold tracking-widest text-muted uppercase">Run details</h2>
            <dl className="mt-3 grid grid-cols-[110px_1fr] gap-x-4 gap-y-2 text-sm">
              <MetaRow k="Run id">
                <code className="font-mono text-[13px] break-all">{runId}</code>
              </MetaRow>
              <MetaRow k="Scenario">
                <code className="font-mono text-[13px]">{trace.scenario_id}</code>
              </MetaRow>
              <MetaRow k="Status">{trace.status}</MetaRow>
              <MetaRow k="Agent">
                {trace.agent_kind} ({trace.client_mode})
                {trace.model ? <span> · model {trace.model}</span> : <span className="text-muted"> · no model (scripted)</span>}
              </MetaRow>
              <MetaRow k="Seed">
                <span className="font-mono">{trace.seed ?? "—"}</span>
              </MetaRow>
              <MetaRow k="Task">
                <span className="leading-relaxed text-stone-700">{trace.task}</span>
              </MetaRow>
            </dl>
          </section>
        </aside>

        {/* Story timeline */}
        <div className="min-w-0">
          <BeatTimeline key={runId} trace={trace} />
          <div className="mt-8">
            <RawDetails title="Full trace JSON" value={trace} />
          </div>
          <p className="mt-6 text-xs leading-relaxed text-muted">
            Verdict, labels, and highlighted spans are derived in the browser from this
            trace. Synthetic fixture data — credentials shown are deliberately fake.
          </p>
        </div>
      </div>
    </div>
  );
}
