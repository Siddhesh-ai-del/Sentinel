// loading / error / empty states shared by pages.

export function LoadingPanel({ label = "Loading…" }) {
  return (
    <div role="status" className="rounded-3xl border border-hairline bg-panel px-6 py-14 text-center">
      <p className="font-serif text-2xl font-semibold">{label}</p>
      <div aria-hidden="true" className="mx-auto mt-6 h-1.5 w-48 overflow-hidden rounded-full bg-hairline">
        <div className="h-full w-1/3 animate-pulse rounded-full bg-ink" />
      </div>
    </div>
  );
}

export function ErrorPanel({ title, message, onRetry }) {
  return (
    <div role="alert" className="rounded-3xl border border-block-ink/30 bg-block-bg px-6 py-12 text-center">
      <h2 className="font-serif text-2xl font-semibold text-block-ink">{title}</h2>
      <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-ink/80">{message}</p>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="mt-5 rounded-full bg-ink px-5 py-2 text-sm font-semibold text-white hover:bg-stone-800"
        >
          Try again
        </button>
      ) : null}
    </div>
  );
}

export function EmptyPanel({ title, children }) {
  return (
    <div className="rounded-3xl border border-dashed border-stone-300 bg-panel px-6 py-14 text-center">
      <h2 className="font-serif text-2xl font-semibold">{title}</h2>
      <div className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-muted">{children}</div>
    </div>
  );
}
