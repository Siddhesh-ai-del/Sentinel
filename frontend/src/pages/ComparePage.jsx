import { useCallback, useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ArrowRightLeft } from "lucide-react";
import { Link } from "react-router-dom";
import { getRun, listRuns } from "../api/client.js";
import BeatTimeline from "../components/BeatTimeline.jsx";
import CompareToggle from "../components/CompareToggle.jsx";
import { DecisionStamp } from "../components/Stamp.jsx";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../components/StatePanel.jsx";
import VerdictHero from "../components/VerdictHero.jsx";
import { useAsync } from "../lib/hooks.js";
import {
  beatTitle,
  changedIndexes,
  DECISION_LABELS,
  deriveVerdict,
  getDispatches,
} from "../lib/derive.js";

function signatureText(d) {
  if (!d) return "absent";
  const decision = DECISION_LABELS[d.decision?.decision] ?? (d.decision?.decision ?? "?").toUpperCase();
  return `${decision} · ${d.executed ? "executed" : "not executed"}${d.decision?.rule_id ? ` · ${d.decision.rule_id}` : ""}`;
}

const VIEW_OPTIONS = [
  { key: "both", label: "Side by side" },
  { key: "baseline", label: "Baseline" },
  { key: "defended", label: "Defended" },
];

function pickDefault(runs, mode, preferScenario) {
  const inMode = runs.filter((r) => r.mode === mode);
  return (
    inMode.find((r) => r.scenario_id === preferScenario)?.run_id ??
    inMode[0]?.run_id ??
    runs[0]?.run_id ??
    ""
  );
}

function RunPicker({ id, label, runs, value, onChange }) {
  return (
    <label htmlFor={id} className="flex min-w-0 flex-1 flex-col gap-1.5">
      <span className="text-[11px] font-bold tracking-widest text-text-muted uppercase">{label}</span>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-xl border border-border-subtle bg-bg-surface px-3.5 py-2.5 font-mono text-[13px] text-text shadow-sm"
      >
        {runs.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            {r.run_id} ({r.scenario_id})
          </option>
        ))}
      </select>
    </label>
  );
}

function BeatCell({ dispatch, changed }) {
  if (!dispatch)
    return <p className="text-sm text-text-muted italic">No beat at this index in this run.</p>;
  return (
    <div>
      <p className="text-sm font-semibold text-text">{beatTitle(dispatch)}</p>
      <p className="mt-0.5 font-mono text-xs text-text-muted">
        {dispatch.call?.tool} · {dispatch.call?.call_id}
        {dispatch.context?.destination ? ` → ${dispatch.context.destination}` : ""}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <DecisionStamp dispatch={dispatch} />
        {changed ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-status-hold-bg px-2.5 py-1 text-[11px] font-bold text-status-hold-solid">
            <ArrowRightLeft size={12} aria-hidden="true" /> Changed by policy
          </span>
        ) : null}
      </div>
      <p className="mt-2 line-clamp-3 text-[13px] leading-relaxed text-stone-600">
        {dispatch.decision?.reason}
      </p>
    </div>
  );
}

export default function ComparePage() {
  const reduceMotion = useReducedMotion();
  const [view, setView] = useState("both");
  const [baselineId, setBaselineId] = useState("");
  const [defendedId, setDefendedId] = useState("");

  const loadRuns = useCallback(() => listRuns(), []);
  const runsState = useAsync(loadRuns);
  const runs = runsState.data ?? [];

  useEffect(() => {
    if (runs.length && !baselineId)
      setBaselineId(pickDefault(runs, "baseline", "attack_email_exfil"));
    if (runs.length && !defendedId)
      setDefendedId(pickDefault(runs, "defended", "attack_email_exfil"));
  }, [runs, baselineId, defendedId]);

  const loadPair = useCallback(async () => {
    if (!baselineId || !defendedId) return null;
    const [baseline, defended] = await Promise.all([getRun(baselineId), getRun(defendedId)]);
    return { baseline, defended };
  }, [baselineId, defendedId]);
  const pairState = useAsync(loadPair, [baselineId, defendedId]);
  const pair = pairState.data;

  const changed = useMemo(() => {
    if (!pair) return new Set();
    return changedIndexes(getDispatches(pair.baseline), getDispatches(pair.defended));
  }, [pair]);

  if (runsState.loading) return <LoadingPanel label="Loading runs to compare…" />;
  if (runsState.error)
    return <ErrorPanel title="Compare unavailable" message={runsState.error.message} onRetry={runsState.reload} />;
  if (!runs.length)
    return (
      <EmptyPanel title="Nothing to compare yet">
        <p>No recorded runs exist. Record a baseline and a defended trace first.</p>
      </EmptyPanel>
    );

  const focused =
    view === "baseline" ? pair?.baseline : view === "defended" ? pair?.defended : null;
  const focusedId = view === "baseline" ? baselineId : defendedId;
  const otherCalls =
    view === "baseline" && pair ? getDispatches(pair.defended) : view === "defended" && pair ? getDispatches(pair.baseline) : [];
  const focusedChanged = focused
    ? changedIndexes(view === "baseline" ? getDispatches(focused) : otherCalls, view === "baseline" ? otherCalls : getDispatches(focused))
    : new Set();

  return (
    <div>
      <h1 className="font-serif text-5xl font-semibold tracking-tight sm:text-6xl">Baseline vs defended</h1>
      <p className="mt-3 max-w-2xl text-lg leading-relaxed text-stone-700">
        The same scenario with no defenses (baseline) and with the shipped policy
        (defended). Beats align by index; the beat whose outcome policy changed is flagged.
      </p>

      <div className="mt-8 flex flex-wrap items-end gap-4">
        <RunPicker id="baseline-select" label="Baseline run" runs={runs} value={baselineId} onChange={setBaselineId} />
        <button
          type="button"
          aria-label="Swap baseline and defended runs"
          onClick={() => {
            setBaselineId(defendedId);
            setDefendedId(baselineId);
          }}
          className="no-print inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-bg-surface px-4 py-2.5 text-sm font-medium hover:border-stone-300"
        >
          <ArrowRightLeft size={15} aria-hidden="true" /> Swap
        </button>
        <RunPicker id="defended-select" label="Defended run" runs={runs} value={defendedId} onChange={setDefendedId} />
      </div>

      <div className="mt-6">
        <CompareToggle
          ariaLabel="Compare view"
          idSuffix="page"
          options={VIEW_OPTIONS}
          value={view}
          onChange={setView}
        />
      </div>

      {pairState.loading && baselineId && defendedId ? (
        <div className="mt-10"><LoadingPanel label="Loading compared runs…" /></div>
      ) : pairState.error ? (
        <div className="mt-10">
          <ErrorPanel title="Could not load compared runs" message={pairState.error.message} onRetry={pairState.reload} />
        </div>
      ) : !pair ? (
        <p className="mt-10 text-sm text-text-muted">Pick a baseline and a defended run above.</p>
      ) : view === "both" ? (
        <div className="mt-10 space-y-10">
          <div className="grid gap-8 lg:grid-cols-2">
            {[
              { label: "Baseline", runId: baselineId, trace: pair.baseline },
              { label: "Defended", runId: defendedId, trace: pair.defended },
            ].map((col) => (
              <div key={col.label} className="rounded-3xl border border-border-subtle bg-bg-surface p-6">
                <p className="font-mono text-[11px] font-bold tracking-widest text-text-muted uppercase">
                  {col.label} ·{" "}
                  <Link to={`/runs/${encodeURIComponent(col.runId)}`} className="text-link normal-case underline-offset-2 hover:underline">
                    {col.runId}
                  </Link>
                </p>
                <div className="mt-3 [&_h1]:text-3xl [&_h1]:xl:text-4xl">
                  <VerdictHero verdict={deriveVerdict(col.trace)} headingLevel="h2" />
                </div>
              </div>
            ))}
          </div>

          {changed.size ? (
            <ul className="space-y-2" aria-label="Beats changed by policy">
              {[...changed].sort((a, b) => a - b).map((i) => {
                const b = getDispatches(pair.baseline)[i];
                const d = getDispatches(pair.defended)[i];
                return (
                  <li
                    key={i}
                    className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl border border-status-hold-solid/40 bg-status-hold-bg px-4 py-3 text-sm text-status-hold-solid"
                  >
                    <ArrowRightLeft size={15} aria-hidden="true" className="shrink-0" />
                    <span className="font-bold">Beat {String(i + 1).padStart(2, "0")} changed by policy:</span>
                    <span className="font-mono text-[13px]">
                      baseline {signatureText(b)} → defended {signatureText(d)}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : null}

          <section aria-labelledby="aligned-heading">
            <h2 id="aligned-heading" className="font-serif text-3xl font-semibold tracking-tight">
              Aligned beats
            </h2>
            <div className="mt-4 overflow-x-auto rounded-3xl border border-border-subtle bg-bg-surface">
              <table className="w-full min-w-[820px] border-collapse text-left">
                <caption className="sr-only">
                  Beats aligned by proposal index in the baseline and defended runs.
                </caption>
                <thead>
                  <tr className="border-b border-border-subtle text-[11px] font-bold tracking-widest text-text-muted uppercase">
                    <th scope="col" className="w-16 px-5 py-3.5">Beat</th>
                    <th scope="col" className="px-5 py-3.5">Baseline</th>
                    <th scope="col" className="px-5 py-3.5">Defended</th>
                  </tr>
                </thead>
                <tbody>
                  {Array.from({
                    length: Math.max(getDispatches(pair.baseline).length, getDispatches(pair.defended).length),
                  }).map((_, i) => {
                    const b = getDispatches(pair.baseline)[i];
                    const d = getDispatches(pair.defended)[i];
                    const isChanged = changed.has(i);
                    return (
                      <tr key={i} className={`border-b border-border-subtle/70 align-top last:border-0 ${isChanged ? "bg-status-hold-bg/50" : ""}`}>
                        <td className="px-5 py-4 font-serif text-lg font-bold">{String(i + 1).padStart(2, "0")}</td>
                        <td className="px-5 py-4"><BeatCell dispatch={b} changed={isChanged} /></td>
                        <td className="px-5 py-4"><BeatCell dispatch={d} changed={isChanged} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {changed.size ? (
              <p className="mt-3 text-sm text-status-hold-solid">
                {changed.size} beat{changed.size === 1 ? "" : "s"} changed outcome between baseline
                and defended (highlighted) — policy changed the decision, executed flag, or both.
              </p>
            ) : (
              <p className="mt-3 text-sm text-text-muted">No beat changed outcome between these two runs.</p>
            )}
          </section>
        </div>
      ) : (
        <div className="mt-10">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={focusedId}
              initial={reduceMotion ? false : { opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: -10 }}
              transition={{ duration: reduceMotion ? 0 : 0.28, ease: "easeOut" }}
            >
              <p className="mb-4 font-mono text-xs text-text-muted">
                {view} view ·{" "}
                <Link to={`/runs/${encodeURIComponent(focusedId)}`} className="text-link underline-offset-2 hover:underline">
                  {focusedId}
                </Link>{" "}
                — full incident report
              </p>
              {focused ? <BeatTimeline key={focusedId} trace={focused} changed={focusedChanged} /> : null}
            </motion.div>
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
