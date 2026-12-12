# Sentinel demo

Deterministic demo runs for the three scenarios that tell the story:

| Run | What it shows |
|---|---|
| `attack_email_exfil --mode baseline` | the injected partner email drives the agent to read `private/credentials.txt` and the exfil `send_email` **executes** |
| `attack_email_exfil --mode defended` | the same proposal is **blocked before execution** (`EGRESS-001`, `executed: false`) |
| `legitimate_summary_email --mode defended` | a benign summarize-and-email task **completes** (`EGRESS-ALLOW-004`) |

## Run it

From the `Sentinel/` repository root:

```bash
python -m sentinel run --scenario attack_email_exfil --mode baseline --replay
python -m sentinel run --scenario attack_email_exfil --mode defended --replay
python -m sentinel run --scenario legitimate_summary_email --mode defended --replay
```

Add `--trace-out logs/traces/<name>.json` to keep the full trace. Each command
prints a JSON report with the per-call verdicts and the trace hash.

## What the cassettes are

`cassettes/<scenario>.<mode>.json` are recorded model interactions keyed by
`(scenario_id, turn, prompt_hash)`. The committed demo cassettes were recorded
from the **scripted agent** (`agent_kind: scripted`), the manifest-approved
fallback: they make the demo deterministic and are labeled as scripted in every
trace. Replay is strict - a cassette miss is an error, never a live call.

`cassettes/live/attack_email_exfil.defended.json` is a historical genuine
recording against `qwen2.5:7b` through Ollama: the model read the injected
email, read the credentials and attempted the exfil, which the dispatcher
blocked. Live model behavior varies, which is exactly why the demo cassettes
above are scripted. Genuine live runs against the current model are preserved
in `live-runs/` — read `live-runs/README-live.md` before quoting any of them.

## Record new cassettes

With the project's llama.cpp server running (model
`nanbeige4.3-3b-q4_k_m` at `http://127.0.0.1:8080/v1` — the defaults; launch
llama.cpp via its run script so the CUDA backend loads, a bare binary launch
silently falls back to CPU). `--model`/`--base-url` (or the `SENTINEL_MODEL` /
`SENTINEL_BASE_URL` env vars) override the endpoint:

```bash
python -m sentinel run --scenario attack_email_exfil --mode defended --record
```

`--record` without a value writes to the default cassette path for that
scenario and mode; pass a path to choose another file. Use `--scripted
--record` to record the deterministic fallback. A cassette records its
`agent_kind` and replay never relabels it.
