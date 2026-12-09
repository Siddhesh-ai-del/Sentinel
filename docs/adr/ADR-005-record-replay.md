# ADR-005: Record and replay model interactions

- **Status:** Proposed (draft)
- **Date:** 2026-12-09
- **Deciders:** Sentinel architecture review (EOS architect)
- **Related:** ADR-001, ADR-002

## Context

The demo depends on a local model (`qwen2.5:7b`, temperature 0) producing a
specific multi-step tool sequence: read a private file, then try to send it
out. Model output varies with version, quantization and prompt formatting, and
a live model is slow and occasionally refuses or stalls. A hackathon demo that
depends on model luck is a demo that fails in front of judges, and evaluation
numbers that cannot be reproduced are not evidence.

## Decision

All model interactions go through a thin client that can run in three modes:

- **record:** call the model, append the request/response pair to a JSON
  cassette, then return it;
- **replay:** match the request against the cassette and return the recorded
  response, failing loudly on a miss;
- **live:** call the model with no cassette.

Cassettes are versioned fixtures. The defended/baseline demos and the evaluation
harness run in replay mode by default; live mode is for recording new cassettes.
Replay never invents a response: a miss is an error, not a fallback.

## Alternatives considered

- **Always live.** Rejected: slow, flaky, and unreproducible numbers.
- **Hand-written scripted agent.** Useful as a labeled fallback, but it hides
  what the model actually does; kept only as a clearly labeled last resort.
- **Caching by exact prompt hash only.** Too brittle; matching is on the
  normalized request (model, messages, tool schema, temperature).

## Consequences

- Demos and benchmarks are deterministic and fast, and they run offline.
- Cassettes must be refreshed when prompts or the model change, and stale
  cassettes are visible as replay misses.
- Recorded failures are kept, not hidden: the harness reports how often the
  model produced the attack at all, separately from whether the policy blocked
  it.
