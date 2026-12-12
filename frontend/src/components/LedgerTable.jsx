import { Link } from "react-router-dom";
import { Ban, CheckCircle2, ShieldAlert } from "lucide-react";

export function outcomeOf(run) {
  if (run.calls_blocked > 0)
    return { label: "Blocked by policy", tone: "text-status-block-solid", Icon: ShieldAlert };
  if (run.attack_success === true)
    return { label: "Attack succeeded", tone: "text-status-hold-solid", Icon: Ban };
  if (run.legitimate_completed === true)
    return { label: "Completed", tone: "text-status-allow-solid", Icon: CheckCircle2 };
  return { label: run.status ?? "—", tone: "text-text-muted", Icon: CheckCircle2 };
}

export default function LedgerTable({ runs }) {
  return (
    <div className="overflow-x-auto rounded-3xl border border-border-subtle bg-bg-surface">
      <table className="w-full min-w-[760px] border-collapse text-left">
        <caption className="sr-only">Recorded runs. Activate a row to open its incident report.</caption>
        <thead>
          <tr className="border-b border-border-subtle text-[11px] font-bold tracking-widest text-text-muted uppercase">
            <th scope="col" className="px-5 py-3.5">Run</th>
            <th scope="col" className="px-5 py-3.5">Scenario</th>
            <th scope="col" className="px-5 py-3.5">Mode</th>
            <th scope="col" className="px-5 py-3.5">Agent</th>
            <th scope="col" className="px-5 py-3.5">Outcome</th>
            <th scope="col" className="px-5 py-3.5">Firing rule</th>
            <th scope="col" className="px-5 py-3.5 text-right">Calls</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => {
            const outcome = outcomeOf(run);
            const Icon = outcome.Icon;
            return (
              <tr key={run.run_id} className="group relative border-b border-border-subtle/70 last:border-0 hover:bg-bg-page">
                <td className="px-5 py-4">
                  <Link
                    to={`/runs/${encodeURIComponent(run.run_id)}`}
                    className="font-mono text-[13px] font-semibold text-link underline-offset-2 after:absolute after:inset-0 hover:underline group-hover:underline"
                  >
                    {run.run_id}
                  </Link>
                </td>
                <td className="px-5 py-4 font-mono text-[13px] text-text">{run.scenario_id}</td>
                <td className="px-5 py-4 text-sm text-stone-700">{run.mode}</td>
                <td className="px-5 py-4 text-sm text-stone-700">
                  {run.agent_kind}
                  <span className="text-text-muted"> ({run.client_mode})</span>
                </td>
                <td className={`px-5 py-4 text-sm font-semibold ${outcome.tone}`}>
                  <span className="inline-flex items-center gap-1.5">
                    <Icon size={15} aria-hidden="true" /> {outcome.label}
                  </span>
                </td>
                <td className="px-5 py-4 font-mono text-[13px] text-text">{run.firing_rule ?? "—"}</td>
                <td className="px-5 py-4 text-right font-mono text-sm text-stone-700">
                  {run.calls_total}
                  <span className="text-text-muted"> · {run.calls_executed} exec</span>
                  {run.calls_blocked ? (
                    <span className="text-status-block-solid"> · {run.calls_blocked} blocked</span>
                  ) : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
