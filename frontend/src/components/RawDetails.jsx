import { useState } from "react";
import { Check, ChevronDown, Copy } from "lucide-react";

export default function RawDetails({ title, value, defaultOpen = false }) {
  const [copied, setCopied] = useState(false);
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  }

  return (
    <details open={defaultOpen} className="group rounded-2xl border border-hairline bg-panel">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-semibold text-ink [&::-webkit-details-marker]:hidden">
        <ChevronDown
          size={16}
          aria-hidden="true"
          className="shrink-0 text-muted transition-transform group-open:rotate-180"
        />
        {title}
        <span className="ml-auto" />
        <button
          type="button"
          onClick={(e) => {
            e.preventDefault();
            copy();
          }}
          aria-label={`Copy ${title}`}
          className="inline-flex items-center gap-1.5 rounded-full border border-hairline bg-paper px-3 py-1 text-xs font-medium text-muted hover:text-ink"
        >
          {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </summary>
      <pre className="max-h-[480px] overflow-auto border-t border-hairline bg-evidence-bg px-4 py-3 font-mono text-xs leading-relaxed text-evidence-ink">
        {text}
      </pre>
    </details>
  );
}
