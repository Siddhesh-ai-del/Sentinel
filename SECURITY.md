# Security Policy

## Supported versions

No versions have been released yet. Once releases exist, this table will list which versions receive security fixes.

| Version | Supported |
| --- | --- |
| none released | - |

## Reporting a vulnerability

Do not open a public issue for a security problem.

Use GitHub's private vulnerability reporting for this repository:

https://github.com/Siddhesh-ai-del/Sentinel/security/advisories/new

Please include:

- The affected component (agent runtime, policy engine, provenance tracker, trace interface, evaluation harness).
- The version or commit you tested.
- Reproduction steps or a proof of concept, with impact described.
- Any suggested fix or mitigation.

## What to expect

- Acknowledgment on a best-effort basis; this is a pre-release project maintained by volunteers with no service-level agreement.
- Investigation and a written assessment of the report.
- Credit in the advisory unless you ask to remain anonymous.
- No public disclosure before a fix or mitigation is agreed with you.

## Scope

In scope:

- Policy-engine bypasses: a tool call that should have been denied but executes.
- Taint-tracking false negatives: data that reaches a tool argument without its provenance being detected.
- Trace integrity: a decision that cannot be audited from its recorded trace.
- Sandbox escapes of the inert mock tools used in testing.
- Secret leakage in logs, traces or fixtures.

Out of scope:

- Vulnerabilities in third-party dependencies (report them upstream; we still welcome a note).
- Attacks that require real user data or external systems: the project only ever operates on synthetic fixtures.
- Denial of service against demo fixtures.

## User guarantees

- All testing uses synthetic fixtures and inert tools. No real personal data and no external targets.
- Tool calls in the demo environment are mock calls; nothing is ever sent, paid or deleted for real.
- Security-relevant claims in documentation are marked `[UNVERIFIED]` when they cannot be backed by evidence.
