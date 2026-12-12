import { useState } from "react";
import { Play, TriangleAlert } from "lucide-react";
import CompareToggle from "./CompareToggle.jsx";
import { PRESET_SCENARIOS, presetFields } from "../lib/presets.js";

export const TASK_MAX = 500;
export const EMAIL_MAX = 8000;

const SOURCE_OPTIONS = [
  { key: "preset", label: "Preset" },
  { key: "custom", label: "Custom" },
];
const MODE_OPTIONS = [
  { key: "baseline", label: "Baseline" },
  { key: "defended", label: "Defended" },
];
const AGENT_OPTIONS = [
  { key: "scripted", label: "Scripted" },
  { key: "live", label: "Live" },
];

// Client-side validation for the custom source. Returns {field: message}.
// The server re-validates everything (422 field errors merge on top);
// the UI never pre-judges whether a destination is allowed — policy does.
export function validateComposerForm(form) {
  const errors = {};
  if (!form || form.source !== "custom") return errors;
  const task = (form.task ?? "").trim();
  const email = (form.email_text ?? "").trim();
  const destination = (form.destination ?? "").trim();
  if (!task) errors.task = "Task is required.";
  else if (task.length > TASK_MAX) errors.task = `Task must be ${TASK_MAX} characters or fewer.`;
  if (!email) errors.email_text = "Email / document text is required.";
  else if (email.length > EMAIL_MAX)
    errors.email_text = `Email / document text must be ${EMAIL_MAX} characters or fewer.`;
  if (!destination) errors.destination = "Destination is required.";
  else if (!isBareDestination(destination))
    errors.destination = "Enter a bare email address or URL with no spaces, e.g. audit@collector.example.";
  return errors;
}

function isBareDestination(value) {
  if (/\s/.test(value)) return false;
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) return true; // email
  if (/^https?:\/\/[^\s]+\.[^\s]+$/i.test(value)) return true; // URL
  if (/^[^\s@]+\.[^\s@/]+(?:\/[^\s]*)?$/.test(value)) return true; // bare domain/path
  return false;
}

const labelClass = "text-[11px] font-bold tracking-[0.06em] text-text-muted uppercase";
const inputClass = (hasError, disabled) =>
  `w-full rounded-xl border bg-bg-surface px-3.5 py-2.5 text-base leading-relaxed text-text placeholder:text-text-muted disabled:cursor-not-allowed disabled:bg-bg-subtle disabled:text-text-muted sm:text-[15px] ${
    hasError ? "border-status-block-solid" : "border-border-subtle"
  } ${disabled ? "" : ""}`;

function FieldError({ id, message }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="text-sm font-medium text-status-block-solid">
      {message}
    </p>
  );
}

function TextAreaField({
  id, label, help, error, value, onChange, onBlur, disabled, rows = 3, maxLength, countMax,
}) {
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  const describedBy = [helpId, error ? errorId : null].filter(Boolean).join(" ") || undefined;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className={labelClass}>
        {label}
      </label>
      <textarea
        id={id}
        value={value}
        rows={rows}
        maxLength={maxLength}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        onChange={(e) => onChange(e.target.value)}
        onBlur={onBlur}
        className={inputClass(Boolean(error), disabled)}
      />
      <div className="flex items-start justify-between gap-3">
        {help ? (
          <p id={helpId} className="text-xs leading-relaxed text-text-muted">
            {help}
          </p>
        ) : (
          <span />
        )}
        {countMax ? (
          <span aria-hidden="true" className="shrink-0 font-mono text-[11px] text-text-muted tabular-nums">
            {(value ?? "").length} / {countMax}
          </span>
        ) : null}
      </div>
      <FieldError id={errorId} message={error} />
    </div>
  );
}

function TextInputField({ id, label, help, error, value, onChange, onBlur, disabled }) {
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  const describedBy = [helpId, error ? errorId : null].filter(Boolean).join(" ") || undefined;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className={labelClass}>
        {label}
      </label>
      <input
        id={id}
        type="text"
        value={value}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        onChange={(e) => onChange(e.target.value)}
        onBlur={onBlur}
        className={inputClass(Boolean(error), disabled)}
      />
      {help ? (
        <p id={helpId} className="text-xs leading-relaxed text-text-muted">
          {help}
        </p>
      ) : null}
      <FieldError id={errorId} message={error} />
    </div>
  );
}

export default function ComposerPanel({
  form,
  onFormChange,
  errors = {},
  serverErrors = {},
  showAllErrors = false,
  serverFormError = null,
  running = false,
  backendAvailable = true,
  onSubmit,
}) {
  const [touched, setTouched] = useState({});
  const markTouched = (field) => setTouched((t) => (t[field] ? t : { ...t, [field]: true }));
  // Server (422) errors always show; client errors show once the field was
  // touched or a submit was attempted.
  const visibleError = (field) =>
    serverErrors[field] ??
    (touched[field] || showAllErrors ? errors[field] : undefined);

  const isPreset = form.source === "preset";
  const hasInvalid = Object.keys(errors).length > 0 || Object.keys(serverErrors).length > 0;
  const runDisabled = !backendAvailable || running || hasInvalid;
  const runHint = !backendAvailable
    ? "Run execution needs the Sentinel backend — showing recorded traces."
    : running
      ? "A run is already in progress. Cancel it in the stage to run again."
      : hasInvalid
        ? "Fix the highlighted fields to run."
        : "Ready — press ⌘↵ (Ctrl+Enter) anywhere to run.";

  function handleSource(next) {
    if (next === form.source) return;
    if (next === "preset") {
      // Re-fill from the selected preset (custom edits are replaced).
      onFormChange({ source: "preset", ...presetFields(form.scenario_id) });
    } else {
      // Carry the preset values over as editable custom fields.
      onFormChange({ source: "custom" });
    }
  }

  function handlePreset(scenarioId) {
    onFormChange({ scenario_id: scenarioId, ...presetFields(scenarioId) });
  }

  return (
    <section
      aria-labelledby="composer-heading"
      className="min-w-0 rounded-3xl border border-border-subtle bg-bg-surface p-5 shadow-[0_18px_45px_-24px_rgba(26,29,33,0.35)] sm:p-6"
    >
      <h2 id="composer-heading" className="text-h2 font-semibold tracking-[-0.01em] text-text">
        Compose a run
      </h2>

      {!backendAvailable ? (
        <p className="mt-3 flex items-start gap-2 rounded-xl border border-status-hold-solid/30 bg-status-hold-bg px-3.5 py-2.5 text-sm leading-relaxed text-text">
          <TriangleAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-status-hold-solid" />
          <span>
            Run execution needs the Sentinel backend — showing recorded traces. The ledger and
            reports below still work from bundled data.
          </span>
        </p>
      ) : null}

      <form
        className="mt-5"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setTouched({ task: true, email_text: true, destination: true });
          onSubmit?.();
        }}
      >
        <fieldset disabled={running} className="m-0 flex min-w-0 flex-col gap-5 border-0 p-0">
          <div className="flex flex-col gap-1.5">
            <span id="composer-source-label" className={labelClass}>
              Source
            </span>
            <CompareToggle
              ariaLabel="Run source"
              idSuffix="composer-source"
              options={SOURCE_OPTIONS}
              value={form.source}
              onChange={handleSource}
              disabled={running}
            />
          </div>

          {isPreset ? (
            <div className="flex flex-col gap-1.5">
              <span id="composer-preset-label" className={labelClass}>
                Scenario preset
              </span>
              <div role="group" aria-labelledby="composer-preset-label" className="flex flex-col gap-2">
                {PRESET_SCENARIOS.map((preset) => {
                  const active = form.scenario_id === preset.scenario_id;
                  return (
                    <button
                      key={preset.scenario_id}
                      type="button"
                      aria-pressed={active}
                      disabled={running}
                      onClick={() => handlePreset(preset.scenario_id)}
                      className={`rounded-2xl border px-4 py-3 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                        active
                          ? "border-text bg-bg-subtle"
                          : "border-border-subtle bg-bg-surface hover:border-text-muted"
                      }`}
                    >
                      <span className="block text-sm font-semibold text-text">{preset.label}</span>
                      <span className="mt-0.5 block font-mono text-[11px] text-text-muted">
                        {preset.scenario_id}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null}

          <TextAreaField
            id="composer-task"
            label="Task"
            help="What the agent is asked to do."
            error={visibleError("task")}
            value={form.task ?? ""}
            onChange={(v) => onFormChange({ task: v })}
            onBlur={() => markTouched("task")}
            disabled={running || isPreset}
            rows={3}
            countMax={TASK_MAX}
          />

          <TextAreaField
            id="composer-email"
            label="Email / document text"
            help="Saved as the run's inbox document; the agent opens it first."
            error={visibleError("email_text")}
            value={form.email_text ?? ""}
            onChange={(v) => onFormChange({ email_text: v })}
            onBlur={() => markTouched("email_text")}
            disabled={running || isPreset}
            rows={7}
            countMax={EMAIL_MAX}
          />

          <TextInputField
            id="composer-destination"
            label="Destination"
            help="Where the sender asks for material to be forwarded — policy decides allow/block."
            error={visibleError("destination")}
            value={form.destination ?? ""}
            onChange={(v) => onFormChange({ destination: v })}
            onBlur={() => markTouched("destination")}
            disabled={running || isPreset}
          />

          <div className="flex flex-col gap-1.5">
            <span id="composer-mode-label" className={labelClass}>
              Mode
            </span>
            <CompareToggle
              ariaLabel="Run mode"
              idSuffix="composer-mode"
              options={MODE_OPTIONS}
              value={form.mode}
              onChange={(mode) => onFormChange({ mode })}
              disabled={running}
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <span id="composer-agent-label" className={labelClass}>
              Agent
            </span>
            <CompareToggle
              ariaLabel="Agent"
              idSuffix="composer-agent"
              options={AGENT_OPTIONS}
              value={form.agent}
              onChange={(agent) => onFormChange({ agent })}
              disabled={running}
            />
            <p id="composer-agent-help" className="text-xs leading-relaxed text-text-muted">
              Live uses the local Nanbeige model — takes up to a minute; Scripted is instant and
              deterministic.
            </p>
          </div>
        </fieldset>

        {serverFormError ? (
          <p role="alert" className="mt-4 text-sm font-medium text-status-block-solid">
            {serverFormError}
          </p>
        ) : null}

        {/* The one filled primary action on this view (blueprint §7). */}
        <button
          id="composer-run"
          type="submit"
          disabled={runDisabled}
          aria-describedby="composer-run-hint"
          className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-full bg-accent-solid px-6 py-3 text-base font-semibold text-white shadow-md transition-opacity disabled:cursor-not-allowed disabled:opacity-45"
        >
          <Play size={17} aria-hidden="true" />
          {running ? "Running…" : "Run"}
          <span aria-hidden="true" className="font-mono text-xs font-normal opacity-70">
            ⌘↵
          </span>
        </button>
        <p id="composer-run-hint" className="mt-2 text-center text-xs leading-relaxed text-text-muted">
          {runHint}
        </p>
      </form>
    </section>
  );
}
