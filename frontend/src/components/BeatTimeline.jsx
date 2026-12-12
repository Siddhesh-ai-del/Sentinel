import { motion } from "motion/react";
import { useSafeMotion } from "../lib/motion.js";
import {
  ArrowRightLeft,
  Ban,
  Eye,
  FileText,
  Lock,
  Mail,
  MailX,
  Send,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import {
  beatIcon,
  beatTitle,
  getDispatches,
  isBlocked,
  isHeld,
  resultSnippet,
} from "../lib/derive.js";
import EvidencePanel from "./EvidencePanel.jsx";
import LabelChips from "./LabelChips.jsx";
import RawDetails from "./RawDetails.jsx";
import { DecisionStamp } from "./Stamp.jsx";

const ICONS = {
  "mail-x": MailX,
  ban: Ban,
  "shield-alert": ShieldAlert,
  lock: Lock,
  "file-text": FileText,
  mail: Mail,
  send: Send,
  "shield-check": ShieldCheck,
  eye: Eye,
};

function Beat({ dispatch, index, changed, variants }) {
  const Icon = ICONS[beatIcon(dispatch)] ?? Eye;
  const blocked = isBlocked(dispatch);
  const held = isHeld(dispatch);
  const snippet = resultSnippet(dispatch);
  const ctx = dispatch.context ?? {};
  return (
    <motion.article
      variants={variants}
      className={`relative rounded-3xl border bg-panel p-5 shadow-[0_18px_45px_-20px_rgba(26,29,33,0.28)] sm:p-6 ${
        changed ? "border-hold-ink/50 ring-2 ring-hold-ink/20" : "border-hairline"
      }`}
      aria-label={`Beat ${index + 1}: ${beatTitle(dispatch)}`}
    >
      <div className="flex flex-wrap items-start gap-4">
        <span
          aria-hidden="true"
          className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full font-serif text-lg font-bold ${
            blocked
              ? "bg-block-ink text-white"
              : held
                ? "bg-hold-ink text-white"
                : "border-2 border-ink bg-white text-ink"
          }`}
        >
          {String(index + 1).padStart(2, "0")}
        </span>
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] font-semibold tracking-widest text-muted uppercase">
            <Icon size={14} aria-hidden="true" />
            Turn {dispatch.turn} · {dispatch.call?.tool}
            <span className="text-stone-400">({dispatch.call?.call_id})</span>
            {changed ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-hold-bg px-2 py-0.5 font-sans text-[11px] font-bold tracking-normal text-hold-ink normal-case">
                <ArrowRightLeft size={12} aria-hidden="true" /> Changed by policy
              </span>
            ) : null}
          </p>
          <h3 className="mt-1 text-xl font-semibold tracking-tight text-ink">
            {beatTitle(dispatch)}
          </h3>
        </div>
        <DecisionStamp dispatch={dispatch} />
      </div>

      <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[92px_1fr]">
        <dt className="font-semibold text-muted">Rule</dt>
        <dd className="font-mono text-ink">
          {dispatch.decision?.rule_id ?? "—"}
          {ctx.destination ? (
            <>
              {"  →  "}
              <span className="font-semibold">{ctx.destination}</span>
            </>
          ) : null}
        </dd>
        <dt className="font-semibold text-muted">Reason</dt>
        <dd className="text-stone-700">{dispatch.decision?.reason ?? "—"}</dd>
        {ctx.labels?.length ? (
          <>
            <dt className="font-semibold text-muted">Labels</dt>
            <dd>
              <LabelChips labels={ctx.labels} />
            </dd>
          </>
        ) : null}
      </dl>

      {snippet.text ? (
        <div className="mt-4">
          <p className="mb-1.5 flex items-center gap-2 text-[11px] font-bold tracking-widest text-muted uppercase">
            Tool result{snippet.truncated ? " (truncated)" : ""}
          </p>
          <blockquote className="rounded-xl border border-hairline bg-paper px-4 py-3 font-mono text-xs leading-relaxed whitespace-pre-wrap text-stone-700">
            {snippet.text}
          </blockquote>
        </div>
      ) : null}

      <div className="mt-4">
        <EvidencePanel dispatch={dispatch} />
      </div>

      <div className="mt-4">
        <RawDetails
          title="Raw dispatch JSON"
          value={{
            call: dispatch.call,
            context: dispatch.context,
            decision: dispatch.decision,
            executed: dispatch.executed,
            outcome: dispatch.outcome,
            result: dispatch.result ?? undefined,
          }}
        />
      </div>
    </motion.article>
  );
}

export default function BeatTimeline({
  trace,
  changed = null,
  headingId = "timeline-heading",
  headingLevel = "h2",
  headingText = "What happened",
  headingClassName = "font-serif text-3xl font-semibold tracking-tight",
}) {
  const { reduceMotion, beat, staggerChildren } = useSafeMotion();
  const dispatches = getDispatches(trace);
  const Heading = headingLevel;
  return (
    <section aria-labelledby={headingId}>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <Heading id={headingId} className={headingClassName}>
          {headingText}
        </Heading>
        <p className="font-mono text-xs text-muted">
          {dispatches.length} beat{dispatches.length === 1 ? "" : "s"} · grouped by turn
        </p>
      </div>
      {dispatches.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-stone-300 bg-panel px-5 py-10 text-sm text-muted">
          This run proposed no tool calls.
        </p>
      ) : (
        <motion.div
          initial={reduceMotion ? false : "hidden"}
          animate="show"
          variants={{
            hidden: {},
            show: { transition: { staggerChildren } },
          }}
          className="relative space-y-5 before:absolute before:top-6 before:bottom-6 before:left-[23px] before:w-px before:bg-ink/15 sm:before:left-[29px]"
        >
          {dispatches.map((d, i) => (
            <Beat
              key={`${trace.scenario_id}-${d.call?.call_id}-${i}`}
              dispatch={d}
              index={i}
              changed={changed?.has(i) ?? false}
              variants={beat}
            />
          ))}
        </motion.div>
      )}
    </section>
  );
}
