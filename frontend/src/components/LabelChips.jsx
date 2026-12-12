const LABEL_STYLES = {
  confidential: "border-block-ink/40 bg-block-bg text-block-ink",
  untrusted: "border-hold-ink/40 bg-hold-bg text-hold-ink",
  public: "border-allow-ink/40 bg-allow-bg text-allow-ink",
};

export default function LabelChips({ labels, tone = "light" }) {
  if (!labels?.length) return null;
  return (
    <span className="inline-flex flex-wrap gap-1.5" aria-label={`Labels: ${labels.join(", ")}`}>
      {labels.map((l) => (
        <span
          key={l}
          title={`Argument label: ${l}`}
          className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold tracking-wide ${
            LABEL_STYLES[l] ??
            (tone === "dark"
              ? "border-white/30 bg-white/10 text-evidence-ink"
              : "border-hairline bg-paper text-muted")
          }`}
        >
          {l}
        </span>
      ))}
    </span>
  );
}
