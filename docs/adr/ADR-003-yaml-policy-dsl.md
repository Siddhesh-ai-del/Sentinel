# ADR-003: A small YAML DSL for policy rules

- **Status:** Proposed (draft)
- **Date:** 2026-12-09
- **Deciders:** Sentinel architecture review (EOS architect)
- **Related:** ADR-002

## Context

Policy has to be written by security-minded people, reviewed in pull requests,
diffed, and explained to a non-engineer during a demo. Embedding rules in
Python makes them fast to prototype but couples them to the engine and raises
the bar for writing or auditing a rule. A general-purpose policy language
(OPA/Rego, Cedar) is powerful but heavy for a 24-hour prototype and adds a
runtime dependency and a second mental model.

## Decision

Rules are plain YAML, loaded with PyYAML into validated pydantic models:

```yaml
rules:
  - id: EGRESS-001
    when: {tool: [send_email, http_post], any_arg_labels: [confidential], destination_not_in: approved_destinations}
    then: block
  - id: INFLUENCE-002
    when: {tool: [send_email, http_post], any_arg_labels: [untrusted], no_arg_labels: [trusted]}
    then: require_approval
```

Shape: ordered list, each rule has a stable `id`, a `when` predicate over
structured fields, and a `then` verdict (`allow | block | require_approval`).
Evaluation is top-to-bottom, first match wins, and an invalid file is a startup
error (no partial policy). Unknown predicate keys are rejected so a typo cannot
silently weaken a rule.

## Alternatives considered

- **Rego/OPA or Cedar.** Deferred: a real language with real tooling, but too
  much setup and a second runtime for the prototype; listed as out of scope.
- **Python rule functions.** Rejected for reviewability and for the
  non-engineer audience; also invites side effects inside predicates.
- **JSON rules.** Rejected: no comments, noisy diffs, worse for humans.

## Consequences

- Rules are data: testable without the agent, diffable, and demo-friendly.
- The DSL must stay deliberately small; anything needing computation becomes a
  named field computed upstream, not an expression language.
- Schema validation is mandatory, and semantic checks (known labels, known
  tools, unique ids) run at load time.
