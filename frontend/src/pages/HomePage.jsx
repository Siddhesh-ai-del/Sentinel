import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  cancelRun,
  getReport,
  getRun,
  hasRunBackend,
  listRuns,
  startRun,
  subscribeRunEvents,
} from "../api/client.js";
import ComposerPanel, { validateComposerForm } from "../components/ComposerPanel.jsx";
import FigureStrip from "../components/FigureStrip.jsx";
import LedgerSection from "../components/LedgerSection.jsx";
import RunStage from "../components/RunStage.jsx";
import VerdictRail from "../components/VerdictRail.jsx";
import { useAsync } from "../lib/hooks.js";
import { extractFigures, partialTrace } from "../lib/derive.js";
import { presetFields } from "../lib/presets.js";

const FIELD_IDS = {
  task: "composer-task",
  email_text: "composer-email",
  destination: "composer-destination",
};
const FIELD_ORDER = ["task", "email_text", "destination"];

function focusFirstField(errors) {
  for (const field of FIELD_ORDER) {
    if (errors?.[field]) {
      document.getElementById(FIELD_IDS[field])?.focus();
      return;
    }
  }
}

function composeAnnouncement(done) {
  if (!done) return "";
  const parts = [`Run completed with status ${done.status ?? "done"}.`];
  if (typeof done.summary === "string" && done.summary.trim()) parts.push(done.summary.trim());
  else if (done.firing_rule) parts.push(`Firing rule ${done.firing_rule}.`);
  if (done.attack_success === true) parts.push("The attack succeeded.");
  else if (done.legitimate_completed === true) parts.push("The legitimate task completed.");
  return parts.join(" ");
}

export default function HomePage() {
  // Ledger + eval report (bundled data in dev/bundled mode, API otherwise).
  // The workspace itself never blocks on this: the ledger section owns its
  // loading/error states so a refetch after a done run keeps the composer
  // and stage mounted with their state intact.
  const loadData = useCallback(async () => {
    const [runs, report] = await Promise.all([
      listRuns(),
      getReport().catch(() => null),
    ]);
    return { runs, report };
  }, []);
  const { data, error: ledgerError, loading: ledgerLoading, reload: reloadLedger } = useAsync(loadData);
  const runs = data?.runs ?? [];
  const figures = useMemo(() => extractFigures(data?.report), [data]);

  // Composer + run state (ephemeral by design; completed runs live in the
  // ledger/report URLs).
  const [form, setForm] = useState(() => ({
    source: "preset",
    scenario_id: "attack_email_exfil",
    ...presetFields("attack_email_exfil"),
    mode: "defended",
    agent: "scripted",
  }));
  const [phase, setPhase] = useState("idle"); // idle|starting|running|done|error
  const [turns, setTurns] = useState([]);
  const [donePayload, setDonePayload] = useState(null);
  const [completedTrace, setCompletedTrace] = useState(null);
  const [runError, setRunError] = useState(null);
  const [runId, setRunId] = useState(null);
  const [runSeq, setRunSeq] = useState(0);
  const [cancelling, setCancelling] = useState(false);
  const [serverErrors, setServerErrors] = useState({});
  const [serverFormError, setServerFormError] = useState(null);
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [announcement, setAnnouncement] = useState("");

  const unsubscribeRef = useRef(null);
  const runIdRef = useRef(null);
  const cancelTimerRef = useRef(null);
  const announcedForRef = useRef(null);
  const stageHeadingRef = useRef(null);

  const clientErrors = useMemo(() => validateComposerForm(form), [form]);
  const stageTrace = useMemo(
    () =>
      phase === "done" && completedTrace
        ? completedTrace
        : partialTrace(turns, {
            scenario_id: form.source === "preset" ? form.scenario_id : "custom",
            status: phase === "done" ? "completed" : "running",
          }),
    [phase, completedTrace, turns, form.source, form.scenario_id],
  );

  // Close the stream + timers on unmount.
  useEffect(
    () => () => {
      unsubscribeRef.current?.();
      if (cancelTimerRef.current) clearTimeout(cancelTimerRef.current);
    },
    [],
  );

  const loadCompletedTrace = useCallback(async (id) => {
    if (!id) return;
    try {
      setCompletedTrace(await getRun(id));
    } catch {
      // The trace may still be persisting; one short retry, then the rail
      // falls back to the done payload figures.
      setTimeout(async () => {
        try {
          setCompletedTrace(await getRun(id));
        } catch {
          /* keep the done-payload fallback */
        }
      }, 700);
    }
  }, []);

  const handleBeat = useCallback((record) => {
    if (!record || typeof record !== "object") return;
    setTurns((prev) => [...prev, record]);
    setPhase((p) => (p === "starting" ? "running" : p));
  }, []);

  const handleDone = useCallback(
    (payload) => {
      if (cancelTimerRef.current) clearTimeout(cancelTimerRef.current);
      cancelTimerRef.current = null;
      unsubscribeRef.current?.();
      unsubscribeRef.current = null;
      setCancelling(false);
      setDonePayload(payload ?? {});
      setRunError(null);
      setPhase("done");
      const id = payload?.run_id ?? runIdRef.current;
      if (id && announcedForRef.current !== id) {
        announcedForRef.current = id;
        setAnnouncement(composeAnnouncement(payload));
      }
      loadCompletedTrace(id);
      reloadLedger();
    },
    [loadCompletedTrace, reloadLedger],
  );

  const handleStreamError = useCallback((payload) => {
    if (cancelTimerRef.current) clearTimeout(cancelTimerRef.current);
    cancelTimerRef.current = null;
    unsubscribeRef.current?.();
    unsubscribeRef.current = null;
    setCancelling(false);
    const rawMessage = payload?.message ? String(payload.message) : "The run failed.";
    const cancelled =
      payload?.kind === "cancelled" || /cancel/i.test(rawMessage);
    setRunError({
      message: cancelled ? "The run was cancelled before it finished." : rawMessage,
      kind: cancelled ? "cancelled" : payload?.kind ?? "error",
    });
    setPhase("error");
    if (cancelled) {
      // The Cancel button unmounts with this phase; return focus to RUN.
      setTimeout(() => document.getElementById("composer-run")?.focus(), 50);
    }
  }, []);

  const handleSubmit = useCallback(async () => {
    if (!hasRunBackend) return;
    if (phase === "starting" || phase === "running") return;

    const errs = validateComposerForm(form);
    setSubmitAttempted(true);
    if (Object.keys(errs).length) {
      setServerErrors({});
      focusFirstField(errs);
      return;
    }

    setServerErrors({});
    setServerFormError(null);
    setRunError(null);
    setDonePayload(null);
    setCompletedTrace(null);
    setTurns([]);
    setAnnouncement("");
    setCancelling(false);
    setRunId(null);
    runIdRef.current = null;

    const payload =
      form.source === "preset"
        ? { source: "preset", scenario_id: form.scenario_id, mode: form.mode, agent: form.agent }
        : {
            source: "custom",
            task: form.task.trim(),
            email_text: form.email_text,
            destination: form.destination.trim(),
            mode: form.mode,
            agent: form.agent,
          };

    setPhase("starting");
    setRunSeq((s) => s + 1);
    stageHeadingRef.current?.focus();

    let started;
    try {
      started = await startRun(payload);
    } catch (err) {
      const fieldErrors = err?.fieldErrors ?? {};
      const known = {};
      const unknownMessages = [];
      for (const [field, message] of Object.entries(fieldErrors)) {
        if (field in FIELD_IDS) known[field] = message;
        else unknownMessages.push(message);
      }
      if (Object.keys(known).length || unknownMessages.length) {
        // 422: errors land on the composer fields; the stage goes idle.
        setServerErrors(known);
        setServerFormError(unknownMessages.length ? unknownMessages.join(" ") : null);
        setPhase("idle");
        focusFirstField(known);
        return;
      }
      const kind = err?.status === 503 ? "model-unavailable" : err?.status === 409 ? "busy" : "error";
      setRunError({
        message:
          err?.status === 503
            ? `${err.message} Try the Scripted agent instead.`
            : err?.message ?? "The run could not be started.",
        kind,
      });
      setPhase("error");
      return;
    }

    const id = started?.run_id ?? null;
    setRunId(id);
    runIdRef.current = id;
    setPhase("running");
    unsubscribeRef.current?.();
    if (id) {
      unsubscribeRef.current = subscribeRunEvents(id, {
        onBeat: handleBeat,
        onDone: handleDone,
        onError: handleStreamError,
      });
    }
  }, [form, phase, handleBeat, handleDone, handleStreamError]);

  const handleCancel = useCallback(async () => {
    const id = runIdRef.current;
    if (!id || cancelling) return;
    setCancelling(true);
    try {
      await cancelRun(id);
      // The server ends the stream with an `error` event (kind cancelled);
      // fall back locally if it stays silent.
      cancelTimerRef.current = setTimeout(() => {
        unsubscribeRef.current?.();
        unsubscribeRef.current = null;
        setCancelling(false);
        setRunError({ message: "The run was cancelled before it finished.", kind: "cancelled" });
        setPhase("error");
        document.getElementById("composer-run")?.focus();
      }, 4000);
    } catch (err) {
      setCancelling(false);
      setServerFormError(`Could not cancel the run (${err?.message ?? "unknown error"}).`);
    }
  }, [cancelling]);

  // ⌘/Ctrl+↵ runs from anywhere on the workspace (when valid + backend).
  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        handleSubmit();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleSubmit]);

  function handleFormChange(patch) {
    setForm((f) => ({ ...f, ...patch }));
    setServerFormError(null);
    const touchedFields = FIELD_ORDER.filter((f) => f in patch);
    if (touchedFields.length) {
      setServerErrors((prev) => {
        const next = { ...prev };
        for (const f of touchedFields) delete next[f];
        return next;
      });
    }
  }

  return (
    <div>
      <p className="font-mono text-[11px] font-bold tracking-[0.18em] text-text-muted uppercase">
        Control Room · Sentinel
      </p>
      <h1 className="mt-2 font-serif text-h1 font-semibold tracking-tight text-balance text-text">
        Operate a run
      </h1>
      <p className="mt-2 max-w-2xl leading-relaxed text-pretty text-text-muted">
        Compose a run, watch it stream beat by beat, and read the verdict. The policy layer
        decides every call — the UI never fakes an outcome.
      </p>

      <div className="workspace-grid mt-6">
        <ComposerPanel
          form={form}
          onFormChange={handleFormChange}
          errors={clientErrors}
          serverErrors={serverErrors}
          showAllErrors={submitAttempted}
          serverFormError={serverFormError}
          running={phase === "starting" || phase === "running"}
          backendAvailable={hasRunBackend}
          onSubmit={handleSubmit}
        />
        <RunStage
          phase={phase}
          trace={stageTrace}
          error={runError}
          runId={runId}
          runSeq={runSeq}
          cancelling={cancelling}
          headingRef={stageHeadingRef}
          onCancel={handleCancel}
          onRetry={handleSubmit}
        />
        <aside className="workspace-rail">
          <VerdictRail
            phase={phase}
            trace={phase === "done" ? completedTrace : stageTrace}
            done={donePayload}
            error={runError}
            runId={runId}
            announcement={announcement}
          />
        </aside>
      </div>

      <div className="mt-10">
        <LedgerSection runs={runs} loading={ledgerLoading} error={ledgerError} onRetry={reloadLedger} />
      </div>

      {figures ? (
        <section aria-labelledby="eval-figures-heading" className="mt-12">
          <h2 id="eval-figures-heading" className="font-serif text-2xl font-semibold tracking-tight text-text">
            Evaluation figures
          </h2>
          <div className="mt-4">
            <FigureStrip figures={figures} />
          </div>
          <p className="mt-2 font-mono text-xs text-text-muted">
            scripted-agent evaluation ·{" "}
            <Link className="text-link underline-offset-2 hover:underline" to="/metrics">
              methodology on Metrics
            </Link>
          </p>
        </section>
      ) : null}
    </div>
  );
}
