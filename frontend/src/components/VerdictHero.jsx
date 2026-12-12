import { VerdictGlassStamp } from "./Stamp.jsx";

const HEADLINE_TONE = {
  blocked: "text-block-ink",
  held: "text-hold-ink",
  baseline: "text-ink",
  completed: "text-allow-ink",
  empty: "text-ink",
  status: "text-ink",
};

// Serif verdict headline + one-sentence cause + glass rule stamp.
export default function VerdictHero({ verdict, headingLevel = "h1" }) {
  const Heading = headingLevel;
  return (
    <div>
      <Heading
        id={headingLevel === "h1" ? "verdict-heading" : undefined}
        className={`font-serif text-[42px] leading-[1.05] font-semibold tracking-tight text-balance sm:text-5xl xl:text-[56px] ${
          HEADLINE_TONE[verdict.kind] ?? "text-ink"
        }`}
      >
        {verdict.headline}
      </Heading>
      <p className="mt-4 max-w-md text-lg leading-relaxed text-stone-700">{verdict.cause}</p>
      <div className="mt-5 empty:mt-0">
        <VerdictGlassStamp verdict={verdict} />
      </div>
    </div>
  );
}
