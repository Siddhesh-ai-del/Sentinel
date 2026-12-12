import { Glass } from "@samasante/liquid-glass";
import { Scale } from "lucide-react";
import { DECISION_LABELS, isBlocked, isHeld } from "../lib/derive.js";

// Per-dispatch decision stamp: text label + executed state, never colour-only.
export function DecisionStamp({ dispatch }) {
  const decision = dispatch.decision?.decision ?? "unknown";
  const label = DECISION_LABELS[decision] ?? decision.toUpperCase();
  const blocked = isBlocked(dispatch);
  const held = isHeld(dispatch);
  const style = blocked
    ? "border-block-ink bg-block-bg text-block-ink"
    : held
      ? "border-hold-ink bg-hold-bg text-hold-ink"
      : "border-allow-ink bg-allow-bg text-allow-ink";
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border-2 px-3 py-1 font-mono text-xs font-bold tracking-widest ${style}`}
    >
      {label}
      <span className="font-sans text-xs font-semibold tracking-normal">
        · {dispatch.executed ? "executed" : "not executed"}
      </span>
    </span>
  );
}

// Verdict accent: the samasante <Glass> material pill carrying rule + outcome.
export function VerdictGlassStamp({ verdict }) {
  if (!verdict?.ruleId) return null;
  const blocked = verdict.kind === "blocked";
  const held = verdict.kind === "held";
  const word = blocked ? "BLOCK" : held ? "REQUIRE_APPROVAL" : "ALLOW";
  const tint = blocked
    ? "rgba(220,38,38,0.18)"
    : held
      ? "rgba(220,104,3,0.20)"
      : "rgba(6,118,71,0.16)";
  const ink = blocked ? "text-block-ink" : held ? "text-hold-ink" : "text-allow-ink";
  return (
    <span className="inline-block">
      <Glass
        style={{
          background: tint,
          borderRadius: 999,
          padding: "9px 18px",
          display: "inline-block",
        }}
      >
        <span className={`inline-flex items-center gap-2 font-mono text-sm font-bold tracking-wide ${ink}`}>
          <Scale size={16} aria-hidden="true" />
          {verdict.ruleId} · {word}
        </span>
      </Glass>
    </span>
  );
}
