# ADR-004: HTMX and Jinja templates over React

- **Status:** Proposed (draft)
- **Date:** 2026-12-09
- **Deciders:** Sentinel architecture review (EOS architect)
- **Related:** ADR-001

## Context

The trace UI is a timeline of decisions with expandable details: read-mostly,
server-rendered, no complex client state. The build machine has roughly 8.9 GB
of free disk, and the finale demo has to run offline. A React toolchain means
`node_modules`, a bundler, a lockfile ecosystem and a build step in the critical
path, for a UI that mostly renders server data.

## Decision

Serve the UI from FastAPI with Jinja2 templates and HTMX for partial updates.
Pages render decision records on the server; interactions (expand a call,
filter by verdict, toggle policy) are HTMX requests returning HTML fragments.
No Node toolchain, no client-side state store, no bundler.

## Alternatives considered

- **React/Vite SPA.** Rejected for this scope: disk cost, build complexity,
  duplicated data models between Python and TypeScript, and offline fragility.
- **Server-rendered HTML with full page reloads.** Rejected as clunky for
  filtering and expanding items during a live demo.
- **A desktop UI toolkit.** Rejected: harder to demo and screenshot, and it
  does not share the FastAPI service the harness already needs.

## Consequences

- One language, one process, one dependency set; the demo runs offline after
  install.
- HTML fragments are the API surface, so template discipline matters and the
  fragments need tests.
- The UI stays simple by design; richer charts (P2) may add a small vendored
  library rather than a framework.
- If the product later needs a full SPA, the FastAPI JSON endpoints can back it
  without discarding this work.
