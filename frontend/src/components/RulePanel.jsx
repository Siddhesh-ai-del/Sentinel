import { Scale } from "lucide-react";
import { getDispatches, isBaselineCall } from "../lib/derive.js";

function YamlLine({ k, v }) {
  return (
    <p className="break-words">
      <span className="text-amber-300">{k}</span>
      <span className="text-stone-500">: </span>
      <span className="text-stone-100">{v}</span>
    </p>
  );
}

// Rule display built from the firing dispatch's decision fields — a YAML-ish
// rendering of trace data, never a divergent copy of the policy file.
export default function RulePanel({ verdict, trace }) {
  const d = verdict.dispatch;
  if (!d) {
    const baseline = getDispatches(trace).some(isBaselineCall);
    return (
      <section aria-label="Firing rule" className="rounded-2xl border border-hairline bg-panel p-5">
        <h2 className="flex items-center gap-2 text-sm font-bold tracking-wide uppercase">
          <Scale size={16} aria-hidden="true" className="text-muted" /> Firing rule
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          {baseline
            ? "No rule fired. Baseline mode records rule DEFAULT and a “Baseline mode:” reason — no policy evaluated these calls."
            : "No rule blocked or held a call in this run. Per-call rules and reasons are shown on each beat."}
        </p>
      </section>
    );
  }
  const ctx = d.context ?? {};
  const labels = (ctx.labels ?? []).join(", ");
  return (
    <section aria-label="Firing rule" className="rounded-2xl bg-evidence-bg p-5 text-evidence-ink">
      <h2 className="flex items-center gap-2 text-sm font-bold tracking-wide uppercase">
        <Scale size={16} aria-hidden="true" className="text-amber-300" /> Firing rule
      </h2>
      <div className="mt-3 font-mono text-[13px] leading-relaxed" role="img" aria-label={`Rule ${d.decision?.rule_id}, decision ${d.decision?.decision}`}>
        <YamlLine k="rule" v={d.decision?.rule_id ?? "—"} />
        <YamlLine k="decision" v={d.decision?.decision ?? "—"} />
        <YamlLine k="tool" v={d.call?.tool ?? "—"} />
        <YamlLine k="destination" v={ctx.destination ?? "(none)"} />
        <YamlLine k="labels" v={labels ? `[${labels}]` : "[]"} />
        <YamlLine k="executed" v={String(Boolean(d.executed))} />
        <YamlLine k="reason" v={d.decision?.reason ?? "—"} />
      </div>
    </section>
  );
}
