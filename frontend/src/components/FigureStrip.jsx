import { formatMs, formatRate } from "../lib/derive.js";

function Figure({ value, label, note, tone = "text-text" }) {
  return (
    <div className="px-5 py-5 first:pl-0">
      <p className={`font-serif text-4xl leading-none font-semibold tracking-tight ${tone}`}>
        {value}
      </p>
      <p className="mt-2 text-[11px] font-bold tracking-widest text-text-muted uppercase">{label}</p>
      {note ? <p className="mt-1 text-xs text-text-muted">{note}</p> : null}
    </div>
  );
}

// Ruled aggregate figures from report.json (home page strip).
export default function FigureStrip({ figures }) {
  if (!figures) return null;
  const legitNote =
    figures.legitCompletedRuns != null && figures.legitRunsDefended != null
      ? `${figures.legitCompletedRuns} of ${figures.legitRunsDefended} defended legitimate runs`
      : undefined;
  return (
    <section aria-label="Evaluation figures" className="border-y border-border-subtle">
      <div className="grid grid-cols-2 divide-x divide-border-subtle lg:grid-cols-5">
        <Figure
          value={
            figures.asrBaseline != null && figures.asrDefended != null
              ? `${formatRate(figures.asrBaseline)} → ${formatRate(figures.asrDefended)}`
              : "—"
          }
          label="Attack success rate"
          note="baseline → defended"
        />
        <Figure
          value={figures.wrongBlockRate != null ? formatRate(figures.wrongBlockRate) : "—"}
          label="Wrong-block rate"
          note="legitimate calls blocked"
        />
        <Figure
          value={formatMs(figures.p95Ms)}
          label="Policy p95 latency"
          note={figures.p95Samples ? `n=${figures.p95Samples} re-measured` : undefined}
        />
        <Figure
          value={figures.legitCompletedRuns ?? "—"}
          label="Legitimate completed"
          note={legitNote}
          tone="text-status-allow-solid"
        />
        <Figure
          value={figures.runsTotal ?? "—"}
          label="Runs in report"
          note="scripted agent"
        />
      </div>
    </section>
  );
}
