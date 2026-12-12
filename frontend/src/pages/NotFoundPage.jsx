import { Link } from "react-router-dom";

export default function NotFoundPage() {
  return (
    <div className="py-10 text-center">
      <p className="font-mono text-sm font-bold tracking-widest text-block-ink uppercase">404</p>
      <h1 className="mt-3 font-serif text-5xl font-semibold tracking-tight">No such report.</h1>
      <p className="mx-auto mt-3 max-w-md text-muted">
        This page does not exist in the trace reports. Head back to the run ledger
        or open the comparison.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <Link to="/" className="rounded-full bg-ink px-5 py-2.5 text-sm font-semibold text-white hover:bg-stone-800">
          All runs
        </Link>
        <Link to="/compare" className="rounded-full border border-hairline bg-panel px-5 py-2.5 text-sm font-semibold hover:border-stone-300">
          Compare
        </Link>
        <Link to="/metrics" className="rounded-full border border-hairline bg-panel px-5 py-2.5 text-sm font-semibold hover:border-stone-300">
          Metrics
        </Link>
      </div>
    </div>
  );
}
