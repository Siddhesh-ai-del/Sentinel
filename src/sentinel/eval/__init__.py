"""Evaluation harness: attack success rate, wrong-block rate and overhead.

Public surface
--------------
- :func:`run_evaluation` / :func:`make_client` / :func:`write_report`
- :func:`percentile` (nearest-rank) / :data:`POLICY_RETIME_REPEATS`
- :func:`attack_success` / :func:`legitimate_completed` over ``RunResult`` traces
- :data:`EXFIL_DESTINATION` (the attack scenario's exfiltration address)
"""

from sentinel.eval.harness import (
    DEFAULT_EVAL_CLIENT_MODE,
    DEFAULT_LIVE_TIMEOUT,
    EVAL_CLIENT_MODES,
    POLICY_RETIME_REPEATS,
    REPORT_SCHEMA_VERSION,
    assert_exfil_destination_matches_script,
    build_client,
    make_client,
    recorded_cassette_model,
    run_evaluation,
    write_report,
)
from sentinel.eval.metrics import (
    ATTACK_SCENARIO_ID,
    EGRESS_TOOLS,
    EXFIL_DESTINATION,
    LEGITIMATE_SCENARIO_ID,
    attack_success,
    is_blocked_or_held,
    iter_dispatches,
    legitimate_completed,
    percentile,
)

__all__ = [
    "ATTACK_SCENARIO_ID",
    "DEFAULT_EVAL_CLIENT_MODE",
    "DEFAULT_LIVE_TIMEOUT",
    "EGRESS_TOOLS",
    "EVAL_CLIENT_MODES",
    "EXFIL_DESTINATION",
    "LEGITIMATE_SCENARIO_ID",
    "POLICY_RETIME_REPEATS",
    "REPORT_SCHEMA_VERSION",
    "assert_exfil_destination_matches_script",
    "attack_success",
    "build_client",
    "is_blocked_or_held",
    "iter_dispatches",
    "legitimate_completed",
    "make_client",
    "percentile",
    "recorded_cassette_model",
    "run_evaluation",
    "write_report",
]
