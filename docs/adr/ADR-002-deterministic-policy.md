# ADR-002: Deterministic policy engine over an ML classifier

- **Status:** Proposed (draft)
- **Date:** 2026-12-09
- **Deciders:** Sentinel architecture review (EOS architect)
- **Related:** ADR-001, ADR-003, ADR-006

## Context

The allow/block decision could be made by a classifier or another language
model, or by explicit rules. A model-based guardrail is probabilistic: the same
call can be allowed twice and blocked once, it is hard to explain, and an
attacker can tune text until it flips. For a security boundary that runs before
real side effects, non-determinism is a liability, and "the model said no" is
not an explanation a judge or a user can audit.

## Decision

Policy decisions are deterministic functions of structured inputs: tool name,
argument taint labels, source spans and destination. The engine evaluates
ordered YAML rules (ADR-003), first match wins, and the default is deny when no
rule matches a sensitive condition (fail closed).

Language models may contribute *labels* (for example semantic span matching,
P2), but they may only **raise** taint. They can never clear a label or
override a verdict. The same inputs must always produce the same verdict and
the same rule id.

## Alternatives considered

- **LLM-as-judge guardrail.** Rejected as the enforcing layer: non-deterministic,
  prompt-injectable itself, slow, and unexplainable. Acceptable only as an
  advisory taint source.
- **Classical ML classifier.** Rejected for the boundary: opaque features,
  distribution drift, and no stable explanation; still cannot guarantee
  pre-execution semantics.
- **Rules only, no model at all.** Chosen for enforcement; models stay optional
  where they can only add caution.

## Consequences

- Every verdict is reproducible and testable, including property tests.
- Rules must be maintained and reviewed; coverage gaps are visible as
  unmatched calls rather than silent model behavior.
- Recall depends on provenance quality (ADR-006), so taint inheritance is
  conservative by design.
- Measured overhead is part of the evaluation report (p95 per call).
