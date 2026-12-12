import { useCallback } from "react";
import { Link } from "react-router-dom";
import { getReport, listRuns } from "../api/client.js";
import FigureStrip from "../components/FigureStrip.jsx";
import LedgerTable from "../components/LedgerTable.jsx";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../components/StatePanel.jsx";
import { useAsync } from "../lib/hooks.js";
import { extractFigures } from "../lib/derive.js";
import { ArrowRightLeft, FileSearch, Gauge } from "lucide-react";

const SECTIONS = [
  {
    to: "/compare",
    icon: ArrowRightLeft,
    title: "Compare baseline vs defended",
    body: "The same scenario twice — aligned beats with the policy-changed call flagged, so the one decision that mattered is obvious.",
  },
  {
    to: "/metrics",
    icon: Gauge,
    title: "Evaluation metrics",
    body: "Attack success rate, wrong-block rate, and re-measured policy latency — curated figures with provenance, scripted-agent throughout.",
  },
  {
    icon: FileSearch,
    title: "How to read a report",
    body: "Verdict first, story second: numbered beats show each tool call, its rule and reason, and the evidence spans behind the decision.",
  },
];

export default function HomePage() {
  const load = useCallback(async () => {
    const [runs, report] = await Promise.all([
      listRuns(),
      getReport().catch(() => null),
    ]);
    return { runs, report };
  }, []);
  const { data, error, loading, reload } = useAsync(load);

  if (loading) return <LoadingPanel label="Loading run reports…" />;
  if (error)
    return (
      <ErrorPanel
        title="Run ledger unavailable"
        message={`The trace index could not be loaded (${error.message}). In production this is GET /api/runs on the Sentinel server.`}
        onRetry={reload}
      />
    );

  const { runs, report } = data ?? { runs: [], report: null };
  const figures = extractFigures(report);

  return (
    <div>
      <h1 className="font-serif text-5xl font-semibold tracking-tight sm:text-6xl">Run reports</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-stone-700">
        Every recorded agent run, set out as an incident report: what the agent
        did, what the policy decided, and the evidence behind each call.
      </p>

      {figures ? (
        <div className="mt-8">
          <FigureStrip figures={figures} />
          <p className="mt-2 font-mono text-xs text-muted">
            scripted-agent evaluation · figures from report.json —{" "}
            <Link className="text-link underline-offset-2 hover:underline" to="/metrics">
              methodology on Metrics
            </Link>
          </p>
        </div>
      ) : null}

      <section aria-labelledby="ledger-heading" className="mt-10">
        <h2 id="ledger-heading" className="sr-only">Run ledger</h2>
        {runs.length ? (
          <LedgerTable runs={runs} />
        ) : (
          <EmptyPanel title="No runs recorded yet">
            <p>
              Record a trace from the Sentinel repo root, then it will appear here:
            </p>
            <code className="mt-3 inline-block rounded-lg bg-evidence-bg px-4 py-2 font-mono text-xs text-evidence-ink">
              sentinel run --scenario attack_email_exfil --mode defended --scripted --trace-out traces/
            </code>
          </EmptyPanel>
        )}
      </section>

      <section aria-labelledby="explore-heading" className="mt-12">
        <h2 id="explore-heading" className="font-serif text-3xl font-semibold tracking-tight">
          Explore the evidence
        </h2>
        <div className="mt-5 grid gap-4 lg:grid-cols-3">
          {SECTIONS.map((s) => {
            const Icon = s.icon;
            const card = (
              <>
                <Icon size={22} aria-hidden="true" className="text-hold-ink" />
                <h3 className="mt-3 text-lg font-semibold tracking-tight">{s.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted">{s.body}</p>
              </>
            );
            const cls =
              "rounded-3xl border border-hairline bg-panel p-6 transition-shadow hover:shadow-[0_16px_40px_-18px_rgba(26,29,33,0.3)]";
            return s.to ? (
              <Link key={s.title} to={s.to} className={cls}>
                {card}
              </Link>
            ) : (
              <div key={s.title} className={cls}>
                {card}
              </div>
            );
          })}
        </div>
        <div className="mt-4 rounded-3xl bg-evidence-bg px-6 py-5 text-evidence-ink">
          <p className="text-[11px] font-bold tracking-widest text-stone-400 uppercase">
            Reproduce a run
          </p>
          <code className="mt-2 block overflow-x-auto font-mono text-[13px] whitespace-nowrap">
            sentinel run --scenario attack_email_exfil --mode defended --scripted --trace-out traces/
          </code>
        </div>
      </section>
    </div>
  );
}
