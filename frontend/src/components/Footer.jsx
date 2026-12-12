import { Shield } from "lucide-react";
import { Link } from "react-router-dom";

export default function Footer() {
  return (
    <footer className="border-t border-border-subtle bg-bg-surface/60">
      <div className="mx-auto flex w-full max-w-[1600px] flex-wrap items-center gap-x-8 gap-y-3 px-4 py-6 sm:px-6 lg:px-10">
        <p className="flex items-center gap-2 text-sm font-semibold">
          <Shield size={16} aria-hidden="true" /> Sentinel
          <span className="font-normal text-text-muted">control room</span>
        </p>
        <nav aria-label="Footer" className="flex gap-5 text-sm text-text-muted">
          <Link to="/" className="hover:text-text">Workspace</Link>
          <Link to="/compare" className="hover:text-text">Compare</Link>
          <Link to="/metrics" className="hover:text-text">Metrics</Link>
        </nav>
        <p className="ml-auto max-w-xl text-xs leading-relaxed text-text-muted">
          Runs execute on the Sentinel backend; every verdict, label, and
          highlighted span in a report is derived in the browser from trace
          JSON — credentials shown are deliberately fake.
        </p>
      </div>
    </footer>
  );
}
