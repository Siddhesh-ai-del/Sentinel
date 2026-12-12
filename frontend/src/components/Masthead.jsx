import { Glass } from "@samasante/liquid-glass";
import { FlaskConical, Shield } from "lucide-react";
import { NavLink } from "react-router-dom";

const NAV = [
  { to: "/", label: "Runs", end: true },
  { to: "/compare", label: "Compare", end: false },
  { to: "/metrics", label: "Metrics", end: false },
];

export default function Masthead() {
  return (
    <header className="no-print sticky top-0 z-40 border-b border-hairline bg-paper/75 backdrop-blur-md">
      <div className="mx-auto flex w-full max-w-none flex-wrap items-center gap-x-6 gap-y-2 px-6 py-3 lg:px-14">
        <NavLink to="/" className="flex items-center gap-2.5 text-ink" aria-label="Sentinel trace reports — home">
          <Shield size={22} aria-hidden="true" />
          <span className="text-xl font-bold tracking-tight">Sentinel</span>
          <span className="hidden font-mono text-[11px] font-semibold tracking-widest text-muted uppercase md:inline">
            Trace reports · Rogue Protocol RP-2
          </span>
        </NavLink>

        {/* Primary nav inside the samasante Glass capsule (material mode) */}
        <Glass
          className="ml-auto"
          style={{
            background: "rgba(255,255,255,0.45)",
            borderRadius: 999,
            padding: "5px 6px",
          }}
        >
          <nav aria-label="Primary" className="flex items-center gap-1">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `rounded-full px-4 py-1.5 text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-ink text-white shadow"
                      : "text-stone-700 hover:bg-white/60 hover:text-ink"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </Glass>

        <p className="hidden items-center gap-1.5 font-mono text-xs text-muted xl:flex">
          <FlaskConical size={14} aria-hidden="true" />
          scripted-agent traces
        </p>
      </div>
    </header>
  );
}
