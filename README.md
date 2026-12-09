# Sentinel

[![License](https://img.shields.io/badge/License-Apache--2.0-0F172A?style=for-the-badge&logo=apache&labelColor=0F172A&logoColor=white)](LICENSE)
[![Status](https://img.shields.io/badge/Status-Pre--release-0F172A?style=for-the-badge&logo=rocket&labelColor=0F172A&logoColor=white)](#project-status)
[![Platform](https://img.shields.io/badge/Platform-Linux-0F172A?style=for-the-badge&logo=linux&labelColor=0F172A&logoColor=white)](#overview)
[![Language](https://img.shields.io/badge/Language-Python-0F172A?style=for-the-badge&logo=python&labelColor=0F172A&logoColor=white)](#architecture)

**Causal guardrails for tool-using AI agents: every tool call is checked against its provenance before it runs, and every decision is explained.**

## Overview

Sentinel is an in-path security layer for AI agents that use tools. It sits between the agent's plan and the tool it wants to call, decides whether the call is allowed, and records why. When untrusted content (an email, a document, a web page) steers the agent into moving private data toward an external destination, Sentinel blocks the call before it executes and shows the exact chain of influence that led to the decision.

| Principle | What it means |
| --- | --- |
| Deterministic enforcement | The policy layer, not the language model, decides whether a tool call executes. |
| Provenance over trust | Every argument is traced back to the data that influenced it, and every source carries a trust label. |
| Explainable by default | Every allow or block carries a human-readable causal trace: source span, argument, rule, verdict. |
| Honest evaluation | Results are reported as attack success rate, wrong-block rate and overhead, including the cases where the system fails. |

## Why Sentinel

Modern agents pool system instructions, user prompts, retrieved documents and tool outputs into a single continuous token stream without hard trust boundaries. An indirect prompt injection hidden inside an email, a web page or a database record can hijack the agent's goal and chain together tools that are each individually authorized: read a private file with one tool, send it out with another. Static role-based access control does not help, because the agent is allowed to use every tool involved; the exploit emerges from the sequence. Post-execution dashboards record the breach only after the data has already left the environment.

This class of risk is documented in the [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/) (prompt injection is the first entry) and in the [OWASP Top 10 for Agentic Applications](https://genai.owasp.org/2025/12/09/owasp-top-10-for-agentic-applications-the-benchmark-for-agentic-security-in-the-age-of-autonomous-ai) (agent goal hijack and tool misuse). Simon Willison's ["lethal trifecta"](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) names the combination that makes exfiltration possible: private data, untrusted content, and external communication in the same agent.

Sentinel targets that combination directly. It does not try to make the model trustworthy. It assumes the model can be fooled, and makes the tool boundary enforce the trust decision instead.

## Planned capabilities

- In-path policy enforcement at the tool-call boundary, before execution.
- Provenance and taint tracking from source spans to individual tool arguments.
- A human-readable causal trace for every allow or block decision.
- An attack and defense harness: a baseline hijack, a defended re-run, and a side-by-side comparison.
- A red-team suite of 20+ injection variants, including Hindi and Marathi samples.
- An evaluation report with attack success rate before and after, wrong-block rate on legitimate tasks, and p95 overhead per tool call.
- Record and replay mode, so demos are reproducible rather than dependent on model luck.

> None of these are shipped yet. This repository currently contains planning and community documentation only.

## Project status

Sentinel is pre-release. There is no implementation code, no package and no release at this stage; the design is being developed for the INCURSION 2027 national hackathon (Rogue Protocol track, AI and Agentic Systems). Everything in this repository is planned work unless stated otherwise, and the documentation says so explicitly rather than implying shipped functionality.

### Roadmap

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Problem selection, feasibility research, threat framing | Complete |
| 1 | Idea submission: problem, solution, architecture, feasibility | In progress |
| 2 | Working prototype: agent runtime, policy engine, causal trace, trace UI | Planned |
| 3 | Evaluation harness, red-team suite, public benchmark integration | Planned |
| 4 | Finale build: offline, reproducible demo with recorded replay | Planned |

## Installation

Not yet available. There are no releases and no installable package yet. This section will be replaced with real instructions only when something can actually be installed.

## Development

The Python package lives under `src/sentinel/`. For a local development setup (Python 3.13+, developed on 3.14):

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt

python -m sentinel --help
pytest
```

Runtime dependencies are pinned in `requirements.txt`; `requirements-dev.txt` adds test tooling and an editable install of the package. `.venv` is gitignored and never committed. Architecture decisions are drafted as ADRs in [`docs/adr/`](docs/adr/).

## Architecture

The system is not implemented yet. The intended architecture is:

- **Agent runtime** *(planned)*: a tool-calling loop over a language model (local or hosted), with inert tools such as `read_file`, `send_email`, `http_post` and `search_docs`, bound to synthetic fixtures. No real private data and no external targets are ever used.
- **Provenance tracker** *(planned)*: labels every datum with its origin (trusted instruction, untrusted document, sensitive file) and maps the arguments of each tool call back to the source spans that influenced them.
- **Policy engine** *(planned)*: deterministic, in-path rules over the tool name, the argument provenance and the destination. A denied call never executes, and the engine emits the rule identifier and a plain-language reason.
- **Causal trace store** *(planned)*: one structured record per decision: call, arguments with taint labels, influencing spans, rule, verdict.
- **Trace interface** *(planned)*: a timeline view that shows the attack, the block and the explanation side by side.
- **Evaluation harness** *(planned)*: attack success rate before and after, wrong-block rate on legitimate multi-step tasks, and p95 overhead per tool call, with record and replay for reproducible demos.

## Repository layout

```text
Sentinel/
├── README.md
├── CHANGELOG.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── SUPPORT.md
├── LICENSE
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
├── .gitignore
├── docs/
│   ├── README.md
│   └── adr/                      # ADR-001 .. ADR-006
├── fixtures/                     # synthetic fixtures (planned)
├── scripts/
├── src/
│   └── sentinel/
│       ├── cli.py
│       ├── eval/
│       ├── policy/
│       ├── provenance/
│       ├── runtime/
│       ├── tools/
│       ├── trace/
│       └── ui/
├── tests/
│   └── test_smoke.py
└── .github/
    ├── CODEOWNERS
    ├── PULL_REQUEST_TEMPLATE.md
    └── ISSUE_TEMPLATE/
        ├── config.yml
        ├── bug_report.yml
        └── feature_request.yml
```

## Contributing

Contributions are welcome once the project has an implementation. Read [CONTRIBUTING.md](CONTRIBUTING.md) for bug reports, feature ideas, test-driven development standards and review expectations, and follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

Please do not report vulnerabilities in public issues. See [SECURITY.md](SECURITY.md) for private reporting through GitHub security advisories, scope and what to expect.

## Support

See [SUPPORT.md](SUPPORT.md) for where to get help. This project is pre-release and offers no service-level agreement at this stage.

## License

Licensed under the [Apache License 2.0](LICENSE).
