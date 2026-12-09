# ADR-006: Conservative taint inheritance for unmapped arguments

- **Status:** Proposed (draft)
- **Date:** 2026-12-09
- **Deciders:** Sentinel architecture review (EOS architect)
- **Related:** ADR-002

## Context

Provenance maps each tool argument back to the source spans that influenced it.
Exact matches are easy; paraphrasing is not. If the model rewrites a sentence, or
concatenates a trusted instruction with an untrusted document, a span matcher can
find nothing. The dangerous default is to treat "no match" as "clean", because
that silently drops taint exactly when the model is being creative.

## Decision

The label lattice is `trusted | untrusted | public | internal | confidential`.
Joining labels takes the union, where `untrusted` dominates `trusted` and
confidentiality takes the maximum level. Argument-to-source mapping is tried in
decreasing precision:

1. exact span match;
2. normalized match (case, whitespace, unicode);
3. token-subsequence match;
4. **conservative inheritance**: if nothing matches, the argument inherits the
   join of every source in the current context that could have influenced it,
   rather than being labeled trusted.

A model-based semantic matcher, if enabled, may only *add* labels. No step in
the pipeline can remove a label or lower a confidentiality level.

## Alternatives considered

- **Treat unmatched arguments as trusted.** Rejected: a single paraphrase would
  defeat the defense, and it fails open.
- **Drop the call when mapping is ambiguous.** Rejected as the default: it
  breaks legitimate tasks (high wrong-block rate). Inheritance keeps the call
  reviewable while preserving caution.
- **Full dataflow tracking through the model.** Not available: the model is a
  black box; we only see text in and text out.

## Consequences

- Paraphrased exfiltration stays blocked at the cost of some false positives,
  which the harness measures (wrong-block rate) instead of hiding.
- Labels accumulate within a session; long sessions become more conservative.
  A session reset is explicit, not automatic.
- Span mapping quality is directly measurable: exact vs inherited labels are
  recorded in the trace, so improvements show up in evaluation.
