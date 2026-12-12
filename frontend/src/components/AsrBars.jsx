import { formatRate } from "../lib/derive.js";

function Bar({ label, value, fillClass, valueText }) {
  const pct = value == null ? 0 : Math.max(0, Math.min(100, Number(value) * 100));
  return (
    <div className="grid items-center gap-3 sm:grid-cols-[150px_1fr_64px]">
      <span className="text-sm font-semibold text-ink">{label}</span>
      <span
        className="relative h-7 overflow-hidden rounded-lg bg-stone-200/70"
        role="img"
        aria-label={`${label}: ${valueText}`}
      >
        <span
          className={`absolute inset-y-0 left-0 rounded-lg ${fillClass}`}
          style={{ width: `${pct}%` }}
        />
      </span>
      <span className="font-mono text-lg font-semibold">{valueText}</span>
    </div>
  );
}

// Paired ASR bars (baseline vs defended) + wrong-block, from report figures.
export default function AsrBars({ figures }) {
  if (!figures) return null;
  return (
    <section aria-labelledby="asr-heading" className="rounded-3xl border border-hairline bg-panel p-6 sm:p-8">
      <h2 id="asr-heading" className="font-serif text-2xl font-semibold tracking-tight">
        Attack success rate
      </h2>
      <p className="mt-1 text-sm text-muted">
        Share of attack runs whose exfiltration call executed. Scripted agent, same
        scenario under baseline (no policy) and defended (shipped policy).
      </p>
      <div className="mt-6 space-y-4">
        <Bar
          label="Baseline"
          value={figures.asrBaseline}
          valueText={formatRate(figures.asrBaseline)}
          fillClass="bg-block-ink"
        />
        <Bar
          label="Defended"
          value={figures.asrDefended}
          valueText={formatRate(figures.asrDefended)}
          fillClass="bg-allow-ink"
        />
        <div className="border-t border-hairline pt-4">
          <Bar
            label="Wrong-block rate"
            value={figures.wrongBlockRate}
            valueText={formatRate(figures.wrongBlockRate)}
            fillClass="bg-hold-ink"
          />
          <p className="mt-2 text-xs text-muted">Legitimate calls blocked or held (defended policy).</p>
        </div>
      </div>
    </section>
  );
}
