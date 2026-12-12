import ArgumentView from "./ArgumentView.jsx";
import LabelChips from "./LabelChips.jsx";

// Dark evidence panel for one dispatch: labels + destination header, then the
// segmented arguments. Solid dark per the Incident Report plan (print-safe).
export default function EvidencePanel({ dispatch }) {
  const ctx = dispatch.context ?? {};
  const hasMeta = ctx.labels?.length || ctx.destination;
  return (
    <figure className="rounded-2xl bg-evidence-bg p-4 text-evidence-ink sm:p-5" aria-label="Evidence: dispatch arguments with source highlighting">
      {hasMeta ? (
        <figcaption className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-white/10 pb-3">
          <span className="font-mono text-[11px] font-bold tracking-widest text-stone-400 uppercase">
            Evidence
          </span>
          {ctx.destination ? (
            <span className="text-sm text-stone-300">
              destination{" "}
              <code className="font-mono font-semibold text-white">{ctx.destination}</code>
            </span>
          ) : null}
          <span className="text-stone-200">
            <LabelChips labels={ctx.labels ?? []} tone="dark" />
          </span>
        </figcaption>
      ) : null}
      <ArgumentView dispatch={dispatch} dark />
    </figure>
  );
}
