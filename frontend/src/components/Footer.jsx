import { Shield } from "lucide-react";
import { Link } from "react-router-dom";

export default function Footer() {
  return (
    <footer className="border-t border-hairline bg-panel/60">
      <div className="mx-auto flex w-full max-w-none flex-wrap items-center gap-x-8 gap-y-3 px-6 py-6 lg:px-14">
        <p className="flex items-center gap-2 text-sm font-semibold">
          <Shield size={16} aria-hidden="true" /> Sentinel
          <span className="font-normal text-muted">trace reports</span>
        </p>
        <nav aria-label="Footer" className="flex gap-5 text-sm text-muted">
          <Link to="/" className="hover:text-ink">Runs</Link>
          <Link to="/compare" className="hover:text-ink">Compare</Link>
          <Link to="/metrics" className="hover:text-ink">Metrics</Link>
        </nav>
        <p className="ml-auto max-w-xl text-xs leading-relaxed text-muted">
          Prototype UI over scripted-agent traces — every verdict, label, and
          highlighted span is derived in the browser from trace JSON. No live
          model calls are made from this page.
        </p>
      </div>
    </footer>
  );
}
