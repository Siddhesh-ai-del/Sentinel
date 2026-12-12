import LedgerTable from "./LedgerTable.jsx";

function SkeletonRows() {
  return (
    <div role="status" aria-label="Loading runs" className="overflow-hidden rounded-3xl border border-border-subtle bg-bg-surface">
      <span className="sr-only">Loading runs…</span>
      <div aria-hidden="true" className="divide-y divide-border-subtle">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="flex items-center gap-4 px-5 py-4">
            <div className="h-4 w-44 max-w-[40vw] animate-pulse rounded bg-bg-subtle" />
            <div className="h-4 w-32 animate-pulse rounded bg-bg-subtle" />
            <div className="hidden h-4 w-20 animate-pulse rounded bg-bg-subtle sm:block" />
            <div className="ml-auto h-4 w-24 animate-pulse rounded bg-bg-subtle" />
          </div>
        ))}
      </div>
    </div>
  );
}

export default function LedgerSection({ runs = [], loading = false, error = null, onRetry }) {
  const showTable = runs.length > 0;
  return (
    <section aria-labelledby="ledger-heading" className="min-w-0">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 id="ledger-heading" className="font-serif text-2xl font-semibold tracking-tight text-text">
          Run ledger
        </h2>
        {loading && showTable ? <span className="text-xs text-text-muted">Updating…</span> : null}
      </div>

      <div className="mt-4">
        {loading && !showTable ? (
          <SkeletonRows />
        ) : !showTable && error ? (
          <div role="alert" className="rounded-3xl border border-status-block-solid/30 bg-status-block-bg px-6 py-8 text-center">
            <h3 className="font-serif text-xl font-semibold text-status-block-solid">Run ledger unavailable</h3>
            <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-text">
              The trace index could not be loaded ({error.message}).
            </p>
            {onRetry ? (
              <button
                type="button"
                onClick={onRetry}
                className="mt-4 rounded-full bg-accent-solid px-5 py-2 text-sm font-semibold text-white hover:opacity-90"
              >
                Try again
              </button>
            ) : null}
          </div>
        ) : !showTable ? (
          <div className="rounded-3xl border border-dashed border-border-subtle bg-bg-surface px-6 py-12 text-center">
            <h3 className="font-serif text-xl font-semibold text-text">No runs yet</h3>
            <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-text-muted">
              No runs yet — compose your first run above and it will appear here.
            </p>
          </div>
        ) : (
          <>
            {error ? (
              <p
                role="alert"
                className="mb-3 rounded-2xl border border-status-block-solid/30 bg-status-block-bg px-4 py-3 text-sm text-text"
              >
                The ledger could not be refreshed ({error.message}).{" "}
                {onRetry ? (
                  <button type="button" onClick={onRetry} className="font-semibold text-link underline-offset-2 hover:underline">
                    Try again
                  </button>
                ) : null}
              </p>
            ) : null}
            <LedgerTable runs={runs} />
          </>
        )}
      </div>
    </section>
  );
}
