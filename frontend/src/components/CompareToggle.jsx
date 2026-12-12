import { Glass } from "@samasante/liquid-glass";
import { motion, useReducedMotion } from "motion/react";

// Segmented Baseline/Defended view toggle inside a samasante Glass capsule.
// The active thumb is a motion layout animation; reduced-motion turns it off.
export default function CompareToggle({ options, value, onChange, ariaLabel, idSuffix = "", disabled = false }) {
  const reduceMotion = useReducedMotion();
  return (
    <div role="group" aria-label={ariaLabel}>
      <Glass
        style={{
          background: "rgba(255,255,255,0.45)",
          borderRadius: 999,
          padding: 5,
          display: "inline-block",
        }}
      >
        <div className="flex flex-wrap">
          {options.map((opt) => {
            const active = value === opt.key;
            return (
              <button
                key={opt.key}
                type="button"
                aria-pressed={active}
                disabled={disabled}
                onClick={() => onChange(opt.key)}
                className={`relative rounded-full px-5 py-2.5 text-sm font-semibold whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                  active ? "text-white" : "text-stone-700 hover:text-ink"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId={`compare-thumb-${idSuffix}`}
                    aria-hidden="true"
                    transition={
                      reduceMotion
                        ? { duration: 0 }
                        : { type: "spring", stiffness: 420, damping: 34 }
                    }
                    className="absolute inset-0 rounded-full bg-ink shadow-md"
                  />
                )}
                <span className="relative z-10">{opt.label}</span>
              </button>
            );
          })}
        </div>
      </Glass>
    </div>
  );
}
