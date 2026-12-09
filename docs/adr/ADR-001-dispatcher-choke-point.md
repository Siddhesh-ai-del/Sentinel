# ADR-001: A single dispatcher is the tool-call choke point

- **Status:** Proposed (draft)
- **Date:** 2026-12-09
- **Deciders:** Sentinel architecture review (EOS architect)
- **Related:** ADR-002, ADR-005

## Context

An agent loop can reach tools through several paths: the model's tool-call
output, retry logic, a UI "run this again" button, or future sub-agents. If
each path calls the executor directly, a policy check can be skipped by adding
a path later. Authorization decisions scattered across call sites are also
hard to audit, and the trace can disagree with what actually ran.

## Decision

Every tool call passes through exactly one dispatcher before execution. The
dispatcher is the security boundary:

1. The runtime produces a *proposed* call; it never executes tools itself.
2. The dispatcher asks provenance for argument labels, then policy for a
   verdict.
3. Only an allowed call is handed to the executor, together with a
   policy-signed decision record.
4. The executor is inert: it refuses calls that do not carry a valid decision
   from the dispatcher.

The executor has no other public entry point.

## Alternatives considered

- **Checks inside each tool.** Rejected: repeated logic, easy to forget in a
  new tool, and the check sees less context than a central dispatcher.
- **Middleware around the model client.** Rejected: it sees text, not the
  structured tool call and its parsed arguments, and it cannot guarantee that
  nothing else calls the executor.
- **Post-execution monitoring.** Rejected: a block that happens after the
  email is sent is a report, not a defense.

## Consequences

- One place to enforce policy, record traces and test denial paths.
- The executor is deliberately not useful on its own, which makes bypasses
  visible in review.
- The dispatcher becomes a hot path; its p95 latency is a tracked metric
  (ADR-002).
- New execution paths must be added as dispatcher inputs, not as new callers.
