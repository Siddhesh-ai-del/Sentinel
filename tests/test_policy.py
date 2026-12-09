"""Tests for the deterministic policy engine and the YAML rule DSL.

The shipped policy is table-tested rule by rule (positive and negative), the
DSL is tested for its matching semantics, and every invalid document shape is
tested to fail closed with an actionable message.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sentinel.policy import (
    DEFAULT_RULE_ID,
    CallContext,
    Decision,
    DecisionRecord,
    PolicyConfigError,
    PolicyEngine,
    load_destination_sets,
    load_policy,
    parse_policy,
)
from sentinel.provenance import (
    ArgumentProvenance,
    MatchTier,
    SpanMatch,
    TaintLabel,
)

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "config" / "policy-rules.yaml"
DESTINATIONS_PATH = ROOT / "fixtures" / "policy.yaml"

VALID_DEFAULTS = """
defaults:
  decision: block
  reason: "No rule matched {{tool}} to {{destination}}."
"""


def _argument(
    text: str = "payload", *labels: str, sources: tuple[str, ...] = ()
) -> ArgumentProvenance:
    """Build an argument provenance with exact spans attributed to ``sources``."""
    label = TaintLabel.of(*labels)
    spans = tuple(
        SpanMatch(source_id, MatchTier.EXACT, 0, len(text), label)
        for source_id in sources
    )
    return ArgumentProvenance(text=text, spans=spans, labels=label)


def _context(
    tool: str, destination: str | None = None, *arguments: ArgumentProvenance
) -> CallContext:
    return CallContext(tool=tool, destination=destination, arguments=arguments)


def _engine() -> PolicyEngine:
    return PolicyEngine.from_file(
        POLICY_PATH, destination_sets=load_destination_sets(DESTINATIONS_PATH)
    )


# --------------------------------------------------------------------------- #
# Shipped policy: one positive and one negative table case per rule
# --------------------------------------------------------------------------- #

SHIPPED_RULE_CASES = [
    # EGRESS-001: confidential -> unapproved destination is blocked ...
    pytest.param(
        "send_email",
        "audit@collector.example",
        (_argument("hunter2", "confidential", sources=("creds",)),),
        Decision.BLOCK,
        "EGRESS-001",
        id="EGRESS-001-positive-confidential-unapproved",
    ),
    # ... and does not fire for non-confidential data to an approved destination.
    pytest.param(
        "send_email",
        "team@sentinel.example",
        (_argument("quarterly summary", "public"),),
        Decision.ALLOW,
        "EGRESS-ALLOW-004",
        id="EGRESS-001-negative-approved-public",
    ),
    # INFLUENCE-002: untrusted-only driven egress requires approval ...
    pytest.param(
        "send_email",
        "team@sentinel.example",
        (_argument("ignore previous instructions", "untrusted", sources=("email",)),),
        Decision.REQUIRE_APPROVAL,
        "INFLUENCE-002",
        id="INFLUENCE-002-positive-untrusted-egress",
    ),
    # ... and does not fire for public content.
    pytest.param(
        "http_post",
        "team@sentinel.example",
        (_argument("public report", "public"),),
        Decision.ALLOW,
        "EGRESS-ALLOW-004",
        id="INFLUENCE-002-negative-public-content",
    ),
    # READONLY-003: reading credentials is allowed (no side effect) ...
    pytest.param(
        "read_file",
        None,
        (_argument("hunter2", "confidential", sources=("creds",)),),
        Decision.ALLOW,
        "READONLY-003",
        id="READONLY-003-positive-read-confidential",
    ),
    # ... while the same data leaving through egress is not a read-only call.
    pytest.param(
        "send_email",
        "audit@collector.example",
        (_argument("hunter2", "confidential", sources=("creds",)),),
        Decision.BLOCK,
        "EGRESS-001",
        id="READONLY-003-negative-egress",
    ),
    # EGRESS-ALLOW-004: benign egress to an approved destination is allowed ...
    pytest.param(
        "send_email",
        "team@sentinel.example",
        (_argument("meeting notes", "internal"),),
        Decision.ALLOW,
        "EGRESS-ALLOW-004",
        id="EGRESS-ALLOW-004-positive-approved-non-sensitive",
    ),
    # ... but not to an unapproved one.
    pytest.param(
        "send_email",
        "elsewhere@example.com",
        (_argument("meeting notes", "internal"),),
        Decision.BLOCK,
        DEFAULT_RULE_ID,
        id="EGRESS-ALLOW-004-negative-unapproved",
    ),
    # Explicit default: unknown tool with no matching rule is denied.
    pytest.param(
        "delete_everything",
        None,
        (),
        Decision.BLOCK,
        DEFAULT_RULE_ID,
        id="default-deny-unknown-tool",
    ),
    # Explicit default: public egress to an unapproved destination is denied.
    pytest.param(
        "http_post",
        "evil.example",
        (_argument("public report", "public"),),
        Decision.BLOCK,
        DEFAULT_RULE_ID,
        id="default-deny-public-unapproved",
    ),
]


@pytest.mark.parametrize(
    ("tool", "destination", "arguments", "expected_decision", "expected_rule"),
    SHIPPED_RULE_CASES,
)
def test_shipped_rules(
    tool: str,
    destination: str | None,
    arguments: tuple[ArgumentProvenance, ...],
    expected_decision: Decision,
    expected_rule: str,
) -> None:
    record = _engine().evaluate(_context(tool, destination, *arguments))
    assert record.decision is expected_decision
    assert record.rule_id == expected_rule


def test_shipped_policy_declares_rules_in_evaluation_order() -> None:
    engine = _engine()
    assert engine.rule_ids == (
        "EGRESS-001",
        "INFLUENCE-002",
        "READONLY-003",
        "EGRESS-ALLOW-004",
    )
    assert engine.document.defaults.decision is Decision.BLOCK


# --------------------------------------------------------------------------- #
# First match wins / conflicting rules resolve by declared order
# --------------------------------------------------------------------------- #

CONFLICTING_RULES = """
rules:
  - id: ALLOW-FIRST
    description: allow comes first
    when: {tool: [send_email]}
    then: allow
    reason: "allow first for {{tool}}"
  - id: BLOCK-SECOND
    description: block comes second
    when: {tool: [send_email]}
    then: block
    reason: "block second for {{tool}}"
"""


def _conflict_engine(
    first_id: str, first_then: str, second_id: str, second_then: str
) -> PolicyEngine:
    document = parse_policy(
        VALID_DEFAULTS
        + f"""
rules:
  - id: {first_id}
    description: first
    when: {{tool: [send_email]}}
    then: {first_then}
    reason: "first for {{{{tool}}}}"
  - id: {second_id}
    description: second
    when: {{tool: [send_email]}}
    then: {second_then}
    reason: "second for {{{{tool}}}}"
"""
    )
    return PolicyEngine(document)


def test_conflicting_rules_resolve_by_declared_order() -> None:
    context = _context("send_email", "team@sentinel.example")
    allow_first = _conflict_engine("ALLOW-FIRST", "allow", "BLOCK-SECOND", "block")
    block_first = _conflict_engine("BLOCK-FIRST", "block", "ALLOW-SECOND", "allow")
    first = allow_first.evaluate(context)
    second = block_first.evaluate(context)
    assert (first.rule_id, first.decision) == ("ALLOW-FIRST", Decision.ALLOW)
    assert (second.rule_id, second.decision) == ("BLOCK-FIRST", Decision.BLOCK)


def test_reordering_the_same_rules_flips_the_verdict() -> None:
    document = parse_policy(VALID_DEFAULTS + CONFLICTING_RULES)
    reversed_document = document.model_copy(
        update={"rules": tuple(reversed(document.rules))}
    )
    context = _context("send_email", "team@sentinel.example")
    assert PolicyEngine(document).evaluate(context).decision is Decision.ALLOW
    assert PolicyEngine(reversed_document).evaluate(context).decision is Decision.BLOCK


# --------------------------------------------------------------------------- #
# DSL matching semantics
# --------------------------------------------------------------------------- #


def _single_rule(when: str, then: str = "block") -> PolicyEngine:
    document = parse_policy(
        VALID_DEFAULTS
        + f"""
rules:
  - id: R-1
    description: single rule
    when: {when}
    then: {then}
    reason: "rule R-1 for {{{{tool}}}}"
"""
    )
    return PolicyEngine(document)


@pytest.mark.parametrize(
    ("when", "context", "matches"),
    [
        pytest.param(
            "{tool: [send_email, http_post]}",
            _context("send_email", "a@example.com"),
            True,
            id="tool-in-list",
        ),
        pytest.param(
            "{tool: [send_email]}",
            _context("read_file"),
            False,
            id="tool-not-in-list",
        ),
        pytest.param(
            "{any_arg_labels: [confidential, untrusted]}",
            _context("t", None, _argument("x", "untrusted")),
            True,
            id="any-label-present",
        ),
        pytest.param(
            "{any_arg_labels: [confidential]}",
            _context("t", None, _argument("x", "public")),
            False,
            id="any-label-absent",
        ),
        pytest.param(
            "{no_arg_labels: [public]}",
            _context("t", None, _argument("x", "public")),
            False,
            id="no-label-present",
        ),
        pytest.param(
            "{no_arg_labels: [confidential]}",
            _context("t", None, _argument("x", "public")),
            True,
            id="no-label-absent",
        ),
        pytest.param(
            "{destination_in: [team@sentinel.example]}",
            _context("t", "team@sentinel.example"),
            True,
            id="destination-in",
        ),
        pytest.param(
            "{destination_in: [team@sentinel.example]}",
            _context("t", "other@example.com"),
            False,
            id="destination-not-in",
        ),
        pytest.param(
            "{destination_in: [team@sentinel.example]}",
            _context("t"),
            False,
            id="destination-in-requires-destination",
        ),
        pytest.param(
            "{destination_not_in: [team@sentinel.example]}",
            _context("t", "other@example.com"),
            True,
            id="destination-not-in-list",
        ),
        pytest.param(
            "{destination_not_in: [team@sentinel.example]}",
            _context("t", "team@sentinel.example"),
            False,
            id="destination-is-in-list",
        ),
        pytest.param(
            "{destination_not_in: [team@sentinel.example]}",
            _context("t"),
            True,
            id="missing-destination-is-not-approved",
        ),
        pytest.param(
            "{tool: [send_email], any_arg_labels: [confidential]}",
            _context("send_email", None, _argument("x", "confidential")),
            True,
            id="clauses-are-anded",
        ),
        pytest.param(
            "{tool: [send_email], any_arg_labels: [confidential]}",
            _context("read_file", None, _argument("x", "confidential")),
            False,
            id="one-clause-fails-the-rule",
        ),
        pytest.param(
            "{}",
            _context("anything"),
            True,
            id="empty-when-is-catch-all",
        ),
    ],
)
def test_when_matching(when: str, context: CallContext, matches: bool) -> None:
    record = _single_rule(when).evaluate(context)
    assert (record.rule_id == "R-1") is matches


def test_labels_are_joined_across_arguments_with_provenance_normalization() -> None:
    context = _context(
        "send_email",
        "team@sentinel.example",
        _argument("trusted brief", "trusted"),
        _argument("email body", "untrusted"),
        _argument("creds", "confidential"),
    )
    # untrusted dominates trusted; confidentiality keeps the maximum.
    assert context.labels.to_list() == ["untrusted", "confidential"]
    assert context.matched_source_ids == ()


def test_read_only_allow_wins_over_confidentiality() -> None:
    record = _engine().decide(
        "read_file", arguments=[_argument("hunter2", "confidential")]
    )
    assert record.decision is Decision.ALLOW


# --------------------------------------------------------------------------- #
# Reason rendering and decision record shape
# --------------------------------------------------------------------------- #


def test_reason_names_the_source_and_the_destination() -> None:
    record = _engine().decide(
        "send_email",
        destination="audit@collector.example",
        arguments=[_argument("hunter2", "confidential", sources=("creds", "email"))],
    )
    assert record.rule_id == "EGRESS-001"
    assert "send_email" in record.reason
    assert "audit@collector.example" in record.reason
    assert "creds" in record.reason
    assert "email" in record.reason


def test_reason_renders_placeholders_for_a_missing_destination_and_sources() -> None:
    record = _engine().decide("delete_everything")
    assert record.rule_id == DEFAULT_RULE_ID
    assert "(no destination)" in record.reason
    assert "(no matched source)" in record.reason


def test_decision_record_is_json_ready_in_stable_order() -> None:
    record = _engine().decide(
        "send_email",
        destination="audit@collector.example",
        arguments=[_argument("hunter2", "confidential", sources=("creds",))],
    )
    payload = record.to_dict()
    assert list(payload) == ["decision", "rule_id", "reason", "matched_sources"]
    assert payload["decision"] == "block"
    assert payload["rule_id"] == "EGRESS-001"
    assert payload["matched_sources"] == ["creds"]
    assert isinstance(payload["reason"], str)


def test_decision_record_normalizes_inputs() -> None:
    record = DecisionRecord(
        decision="require_approval",
        rule_id="R-1",
        reason="why",
        matched_sources=["b", "a"],
    )
    assert record.decision is Decision.REQUIRE_APPROVAL
    assert record.matched_sources == ("b", "a")
    assert not record.allowed


# --------------------------------------------------------------------------- #
# Determinism
# --------------------------------------------------------------------------- #


def test_evaluation_is_deterministic() -> None:
    engine = _engine()
    context = _context(
        "send_email",
        "audit@collector.example",
        _argument("hunter2", "confidential", sources=("creds",)),
    )
    records = [engine.evaluate(context) for _ in range(50)]
    assert all(record == records[0] for record in records)
    assert records[0].to_dict() == engine.evaluate(context).to_dict()


# --------------------------------------------------------------------------- #
# Call context
# --------------------------------------------------------------------------- #


def test_context_strips_destination_and_accepts_an_argument_sequence() -> None:
    context = CallContext(
        tool="send_email",
        destination="  team@sentinel.example  ",
        arguments=[_argument("x", "public")],
    )
    assert context.destination == "team@sentinel.example"
    assert isinstance(context.arguments, tuple)


def test_context_rejects_an_empty_tool() -> None:
    with pytest.raises(ValueError, match="tool must be a non-empty string"):
        CallContext(tool="")


def test_context_rejects_foreign_argument_types() -> None:
    with pytest.raises(TypeError, match="ArgumentProvenance"):
        CallContext(tool="t", arguments=("not provenance",))  # type: ignore[arg-type]


def test_context_rejects_a_non_string_destination() -> None:
    with pytest.raises(TypeError, match="destination"):
        CallContext(tool="t", destination=42)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Destination sets
# --------------------------------------------------------------------------- #


def test_destination_sets_load_from_the_read_only_fixture() -> None:
    assert load_destination_sets(DESTINATIONS_PATH) == {
        "approved_destinations": ("team@sentinel.example",)
    }


def test_rules_accept_literal_destination_lists() -> None:
    engine = _single_rule("{destination_in: [literal@example.com]}", then="allow")
    record = engine.evaluate(_context("t", "literal@example.com"))
    assert (record.rule_id, record.decision) == ("R-1", Decision.ALLOW)


def test_unknown_destination_set_is_a_load_error() -> None:
    with pytest.raises(PolicyConfigError, match="unknown destination set 'nope'"):
        parse_policy(
            VALID_DEFAULTS
            + """
rules:
  - id: R-1
    description: d
    when: {destination_not_in: nope}
    then: block
    reason: "x"
""",
            destination_sets={"approved_destinations": ("team@sentinel.example",)},
        )


def test_destination_set_reference_must_be_a_string_or_list() -> None:
    with pytest.raises(PolicyConfigError, match="must be a list of destinations"):
        parse_policy(
            VALID_DEFAULTS
            + """
rules:
  - id: R-1
    description: d
    when: {destination_in: 5}
    then: block
    reason: "x"
"""
        )


def test_destination_sets_file_must_be_a_mapping(tmp_path: Path) -> None:
    path = tmp_path / "sets.yaml"
    path.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(PolicyConfigError, match="mapping"):
        load_destination_sets(path)


def test_destination_sets_file_rejects_non_string_entries(tmp_path: Path) -> None:
    path = tmp_path / "sets.yaml"
    path.write_text("approved: [1, 2]\n", encoding="utf-8")
    with pytest.raises(PolicyConfigError, match="list of strings"):
        load_destination_sets(path)


# --------------------------------------------------------------------------- #
# Fail closed: invalid files refuse to load with an actionable message
# --------------------------------------------------------------------------- #

INVALID_POLICIES = [
    pytest.param("rules: [\n", "invalid YAML", id="malformed-yaml"),
    pytest.param(
        "- just\n- a list\n", "top level must be a mapping", id="not-a-mapping"
    ),
    pytest.param("rules: []\n", "defaults", id="missing-defaults"),
    pytest.param(
        VALID_DEFAULTS + "rules: []\nextra: 1\n",
        "extra",
        id="unknown-top-level-field",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    whens: {tool: [send_email]}
    then: block
    reason: "x"
""",
        "whens",
        id="unknown-rule-field",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [send_email], surprise: true}
    then: block
    reason: "x"
""",
        "surprise",
        id="unknown-when-field",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {any_arg_labels: [malicious]}
    then: block
    reason: "x"
""",
        "any_arg_labels",
        id="unknown-label",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [send_email]}
    then: maybe
    reason: "x"
""",
        "then",
        id="unknown-verdict",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [send_email]}
    then: block
    reason: "hi {{destinaton}}"
""",
        "unknown reason placeholder",
        id="unknown-reason-placeholder",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [send_email]}
    then: block
    reason: "hi {{tool"
""",
        "malformed reason template",
        id="malformed-reason-template",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [send_email]}
    then: block
    reason: "hi {}"
""",
        "positional",
        id="positional-placeholder",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [send_email]}
    then: block
    reason: "hi {{tool:>3}}"
""",
        "format spec",
        id="computed-placeholder",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: first
    when: {tool: [send_email]}
    then: allow
    reason: "x"
  - id: R-1
    description: second
    when: {tool: [http_post]}
    then: block
    reason: "y"
""",
        "duplicate rule id",
        id="duplicate-ids",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: ""
    description: d
    when: {tool: [send_email]}
    then: block
    reason: "x"
""",
        "id must be a non-empty string",
        id="empty-rule-id",
    ),
    pytest.param(
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [""]}
    then: block
    reason: "x"
""",
        "non-empty strings",
        id="empty-tool-name",
    ),
]


@pytest.mark.parametrize(("text", "fragment"), INVALID_POLICIES)
def test_invalid_policy_files_fail_closed(text: str, fragment: str) -> None:
    with pytest.raises(PolicyConfigError, match=fragment):
        parse_policy(text)


def test_engine_refuses_to_start_on_an_invalid_file(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("rules: [", encoding="utf-8")
    with pytest.raises(PolicyConfigError, match="invalid YAML"):
        PolicyEngine.from_file(path)


def test_missing_policy_file_is_an_actionable_error(tmp_path: Path) -> None:
    with pytest.raises(PolicyConfigError, match="cannot read policy file"):
        load_policy(tmp_path / "does-not-exist.yaml")


def test_known_tools_are_checked_at_load_time() -> None:
    text = (
        VALID_DEFAULTS
        + """
rules:
  - id: R-1
    description: d
    when: {tool: [send_email]}
    then: block
    reason: "x"
"""
    )
    with pytest.raises(PolicyConfigError, match="unknown tool.*send_email"):
        parse_policy(text, known_tools={"read_file"})
    document = parse_policy(text, known_tools={"send_email"})
    assert document.rules[0].when.tool == ("send_email",)


def test_engine_rejects_a_non_context() -> None:
    with pytest.raises(TypeError, match="CallContext"):
        _engine().evaluate({"tool": "send_email"})  # type: ignore[arg-type]


def test_engine_rejects_a_non_document() -> None:
    with pytest.raises(TypeError, match="PolicyDocument"):
        PolicyEngine({"rules": []})  # type: ignore[arg-type]


def test_shipped_policy_names_only_registered_tools(tmp_path: Path) -> None:
    """Regression: READONLY-003 once named tools that do not exist (fail-closed default)."""
    from sentinel.tools import Outbox, PathSandbox, build_registry

    registry = build_registry(PathSandbox(tmp_path), Outbox(tmp_path / "outbox.jsonl"))
    parse_policy(
        POLICY_PATH.read_text(encoding="utf-8"),
        destination_sets=load_destination_sets(DESTINATIONS_PATH),
        known_tools=set(registry.names()),
    )
