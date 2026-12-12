import { useMemo, useState } from "react";
import { argName, buildSegments, explainSegment } from "../lib/derive.js";

// One dispatch's arguments, segmented at concrete-span boundaries.
// Highlighted segments are focusable <mark>s; hover/focus/click updates the
// explanation strip (aria-live) with source, match tier, and labels.
export default function ArgumentView({ dispatch, dark = true }) {
  const callArgs = dispatch.call?.arguments ?? {};
  const ctxArgs = dispatch.context?.arguments ?? [];
  const segmentsPerArg = useMemo(
    () => ctxArgs.map((a) => buildSegments(a)),
    // dispatch identity changes when the dataset/run changes (parents key by run)
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dispatch],
  );
  const firstHighlighted = useMemo(() => {
    for (let ai = 0; ai < segmentsPerArg.length; ai++) {
      const si = segmentsPerArg[ai].findIndex((s) => s.highlighted);
      if (si >= 0) return { arg: ai, seg: si };
    }
    return null;
  }, [segmentsPerArg]);
  const [active, setActive] = useState(firstHighlighted);
  const activeSeg =
    active != null ? segmentsPerArg[active.arg]?.[active.seg] : null;
  const explanation = activeSeg ? explainSegment(activeSeg) : null;

  if (!ctxArgs.length) {
    return (
      <p className={`rounded-xl px-4 py-3 font-mono text-sm ${dark ? "bg-evidence-bg text-evidence-ink" : "bg-stone-100 text-stone-600"}`}>
        No arguments recorded.
      </p>
    );
  }

  return (
    <div>
      {ctxArgs.map((arg, ai) => (
        <div key={ai} className={ai > 0 ? "mt-4" : ""}>
          <p
            className={`mb-1.5 font-mono text-[11px] font-semibold tracking-widest uppercase ${
              dark ? "text-stone-400" : "text-stone-500"
            }`}
          >
            {argName(callArgs, arg.text)}
            <span className="ml-2 normal-case tracking-normal">
              {arg.labels?.length ? arg.labels.join(" · ") : "no labels"}
            </span>
          </p>
          <p className="font-mono text-[13px] leading-relaxed break-words whitespace-pre-wrap sm:text-sm">
            {segmentsPerArg[ai].map((seg, si) => {
              if (!seg.highlighted) return <span key={si}>{seg.text}</span>;
              const isActive = active?.arg === ai && active?.seg === si;
              const expl = explainSegment(seg);
              return (
                <mark
                  key={si}
                  tabIndex={0}
                  title={expl ?? undefined}
                  aria-label={`Highlighted span, source ${seg.sourceLabel}. ${expl ?? ""}`}
                  onMouseEnter={() => setActive({ arg: ai, seg: si })}
                  onFocus={() => setActive({ arg: ai, seg: si })}
                  onClick={() => setActive({ arg: ai, seg: si })}
                  className={`cursor-help rounded px-0.5 ${
                    dark
                      ? "bg-amber-300 text-stone-950"
                      : "bg-amber-300 text-stone-950"
                  } ${isActive ? "ring-2 ring-white/90" : ""} ${dark ? "" : "ring-stone-500/40"}`}
                >
                  {seg.text}
                </mark>
              );
            })}
          </p>
        </div>
      ))}
      <p
        aria-live="polite"
        className={`mt-4 min-h-11 rounded-xl px-3.5 py-2.5 text-[13px] leading-snug ${
          dark ? "bg-white/10 text-evidence-ink" : "bg-white text-stone-700"
        }`}
      >
        {explanation ? (
          <>
            <span className="mr-2 font-mono text-[11px] font-bold tracking-widest uppercase opacity-70">
              Span source
            </span>
            {explanation}{" "}
            <span className="font-mono text-xs opacity-80">[{activeSeg.sourceLabel}]</span>
          </>
        ) : (
          "Highlighted text came from the source shown in its explanation (source, match tier, labels). Unhighlighted text matched no registered source directly. Hover or focus a highlight for details."
        )}
      </p>
    </div>
  );
}
