"""The YAML rule DSL: schema, validation and loading (ADR-003).

The document is deliberately tiny::

    defaults:
      decision: block
      reason: "No rule matched {{tool}} to {{destination}}; failing closed."
    rules:
      - id: EGRESS-001
        description: Confidential data must not leave for an unapproved destination.
        when:
          tool: [send_email, http_post]
          any_arg_labels: [confidential]
          destination_not_in: approved_destinations
        then: block
        reason: "Blocked {{tool}} to {{destination}} (sources: {{matched_sources}})."

Every level forbids unknown fields, labels must be real taint tags, rule ids must
be unique, destination-set references must resolve, and reason templates may
only use ``{{tool}}``, ``{{destination}}`` and ``{{matched_sources}}``. Any
violation raises :class:`PolicyConfigError`: there is no partial policy.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    field_validator,
    model_validator,
)

from sentinel.policy.context import CallContext
from sentinel.policy.decision import Decision
from sentinel.provenance import TaintTag

#: Placeholders a reason template may use.
ALLOWED_REASON_FIELDS: frozenset[str] = frozenset(
    {"tool", "destination", "matched_sources"}
)

#: Rendered for ``{{destination}}`` when the call has no egress destination.
NO_DESTINATION = "(no destination)"

#: Rendered for ``{{matched_sources}}`` when no source span was matched.
NO_SOURCES = "(no matched source)"

#: The DSL placeholder syntax: ``{{name}}`` (double braces, unlike str.format).
_PLACEHOLDER_RE = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
_PLACEHOLDER_NAME_RE = re.compile(r"[A-Za-z_]\w*")


class PolicyConfigError(ValueError):
    """The policy file is missing, malformed or semantically invalid.

    Raised while loading; the engine refuses to start rather than run with a
    partial or silently weakened policy.
    """


class _StrictModel(BaseModel):
    """Base for every DSL node: unknown fields are fatal, instances immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class When(_StrictModel):
    """The predicate of a rule; every present clause must hold (logical AND).

    A missing clause is not a constraint. Destination clauses compare against
    :attr:`CallContext.destination`; ``destination_not_in`` also matches a call
    with no destination (``None`` is never in an allow-list).
    """

    tool: tuple[str, ...] | None = None
    any_arg_labels: tuple[TaintTag, ...] | None = None
    no_arg_labels: tuple[TaintTag, ...] | None = None
    destination_in: tuple[str, ...] | None = None
    destination_not_in: tuple[str, ...] | None = None

    @field_validator("tool", "destination_in", "destination_not_in")
    @classmethod
    def _non_empty_entries(
        cls, value: tuple[str, ...] | None
    ) -> tuple[str, ...] | None:
        if value is None:
            return None
        cleaned = tuple(entry.strip() for entry in value)
        if any(not entry for entry in cleaned):
            raise ValueError("entries must be non-empty strings")
        return cleaned

    def matches(self, context: CallContext) -> bool:
        """True when every declared clause accepts ``context``."""
        if self.tool is not None and context.tool not in self.tool:
            return False
        labels = context.labels
        if self.any_arg_labels is not None and not any(
            tag in labels for tag in self.any_arg_labels
        ):
            return False
        if self.no_arg_labels is not None and any(
            tag in labels for tag in self.no_arg_labels
        ):
            return False
        destination = context.destination
        if self.destination_in is not None and destination not in self.destination_in:
            return False
        if (
            self.destination_not_in is not None
            and destination in self.destination_not_in
        ):
            return False
        return True


def render_reason(template: str, context: CallContext) -> str:
    """Render a validated ``{{name}}`` reason template for ``context``."""
    destination = (
        context.destination if context.destination is not None else NO_DESTINATION
    )
    values = {
        "tool": context.tool,
        "destination": destination,
        "matched_sources": ", ".join(context.matched_source_ids) or NO_SOURCES,
    }

    def replace(match: re.Match[str]) -> str:
        name = match.group(1).strip()
        try:
            return values[name]
        except KeyError:
            raise PolicyConfigError(f"unknown reason placeholder {name!r}") from None

    return _PLACEHOLDER_RE.sub(replace, template)


def _validate_reason_template(template: str) -> str:
    """Reject malformed templates and unknown or computed placeholders."""
    if not template.strip():
        raise ValueError("reason must be a non-empty template")
    if "{}" in template:
        raise ValueError(
            "positional placeholders are not allowed; "
            "use {{tool}}, {{destination}} or {{matched_sources}}"
        )
    for match in _PLACEHOLDER_RE.finditer(template):
        name = match.group(1).strip()
        if not _PLACEHOLDER_NAME_RE.fullmatch(name):
            raise ValueError(
                f"placeholder {{{{{name}}}}} may not use a format spec or conversion"
            )
        if name not in ALLOWED_REASON_FIELDS:
            allowed = ", ".join(sorted(ALLOWED_REASON_FIELDS))
            raise ValueError(
                f"unknown reason placeholder {name!r} (allowed: {allowed})"
            )
    remainder = _PLACEHOLDER_RE.sub("", template)
    if "{" in remainder or "}" in remainder:
        raise ValueError(
            "malformed reason template: only {{name}} placeholders are allowed"
        )
    return template


class Rule(_StrictModel):
    """One ordered rule: a predicate, a verdict and an explainable reason."""

    id: str
    description: str
    when: When
    then: Decision
    reason: str

    @field_validator("id")
    @classmethod
    def _id_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("id must be a non-empty string")
        return value

    @field_validator("description")
    @classmethod
    def _description_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("description must be a non-empty string")
        return value

    @field_validator("reason")
    @classmethod
    def _reason_is_valid_template(cls, value: str) -> str:
        return _validate_reason_template(value)

    def matches(self, context: CallContext) -> bool:
        """True when this rule's predicate accepts ``context``."""
        return self.when.matches(context)

    def render_reason(self, context: CallContext) -> str:
        """Render this rule's reason template for ``context``."""
        return render_reason(self.reason, context)


class Defaults(_StrictModel):
    """The verdict when no rule matches; always explicit in the file."""

    decision: Decision
    reason: str

    @field_validator("reason")
    @classmethod
    def _reason_is_valid_template(cls, value: str) -> str:
        return _validate_reason_template(value)

    def render_reason(self, context: CallContext) -> str:
        """Render this default's reason template for ``context``."""
        return render_reason(self.reason, context)


class PolicyDocument(_StrictModel):
    """A validated policy: ordered rules plus an explicit default."""

    defaults: Defaults
    rules: tuple[Rule, ...] = ()

    @model_validator(mode="after")
    def _unique_rule_ids(self) -> PolicyDocument:
        seen: set[str] = set()
        duplicates: set[str] = set()
        for rule in self.rules:
            if rule.id in seen:
                duplicates.add(rule.id)
            seen.add(rule.id)
        if duplicates:
            joined = ", ".join(sorted(duplicates))
            raise ValueError(f"duplicate rule id(s): {joined}")
        return self


def load_destination_sets(path: str | Path) -> dict[str, tuple[str, ...]]:
    """Read named destination lists from a YAML mapping.

    ``fixtures/policy.yaml`` is the canonical input::

        approved_destinations:
          - team@sentinel.example
    """
    policy_path = Path(path)
    try:
        text = policy_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyConfigError(
            f"cannot read destination sets from {str(policy_path)!r}: {exc}"
        ) from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PolicyConfigError(
            f"{policy_path}: invalid YAML for destination sets: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise PolicyConfigError(
            f"{policy_path}: destination sets must be a mapping of name -> list"
        )
    sets: dict[str, tuple[str, ...]] = {}
    for name, values in data.items():
        if (
            not isinstance(name, str)
            or not isinstance(values, list)
            or not all(isinstance(value, str) for value in values)
        ):
            raise PolicyConfigError(
                f"{policy_path}: destination set {name!r} must be a list of strings"
            )
        sets[name] = tuple(values)
    return sets


def load_policy(
    path: str | Path,
    *,
    destination_sets: Mapping[str, Iterable[str]] | None = None,
    known_tools: Iterable[str] | None = None,
) -> PolicyDocument:
    """Load and validate a policy file; raises :class:`PolicyConfigError`."""
    policy_path = Path(path)
    try:
        text = policy_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyConfigError(
            f"cannot read policy file {str(policy_path)!r}: {exc}"
        ) from exc
    return parse_policy(
        text,
        source=str(policy_path),
        destination_sets=destination_sets,
        known_tools=known_tools,
    )


def parse_policy(
    text: str,
    *,
    source: str = "<policy>",
    destination_sets: Mapping[str, Iterable[str]] | None = None,
    known_tools: Iterable[str] | None = None,
) -> PolicyDocument:
    """Parse and validate policy YAML text; raises :class:`PolicyConfigError`."""
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PolicyConfigError(f"{source}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise PolicyConfigError(
            f"{source}: top level must be a mapping with 'defaults' and 'rules'"
        )
    resolved = _resolve_destination_sets(
        raw, {name: tuple(values) for name, values in (destination_sets or {}).items()}
    )
    try:
        document = PolicyDocument.model_validate(resolved)
    except ValidationError as exc:
        details = "\n".join(
            f"  - {'.'.join(str(part) for part in error['loc']) or '<root>'}: "
            f"{error['msg']}"
            for error in exc.errors()
        )
        raise PolicyConfigError(f"{source}: invalid policy:\n{details}") from exc
    if known_tools is not None:
        allowed = frozenset(known_tools)
        for rule in document.rules:
            if rule.when.tool is None:
                continue
            unknown = sorted(set(rule.when.tool) - allowed)
            if unknown:
                raise PolicyConfigError(
                    f"{source}: rule {rule.id!r} references unknown tool(s): "
                    f"{', '.join(unknown)}"
                )
    return document


def _resolve_destination_sets(
    raw: dict[str, Any], sets: Mapping[str, tuple[str, ...]]
) -> dict[str, Any]:
    """Replace named destination-set references with their literal values."""
    rules = raw.get("rules")
    if not isinstance(rules, list):
        return raw
    resolved_rules: list[Any] = []
    for index, rule in enumerate(rules):
        if not isinstance(rule, dict) or not isinstance(rule.get("when"), dict):
            resolved_rules.append(rule)
            continue
        when = dict(rule["when"])
        for field in ("destination_in", "destination_not_in"):
            if field in when:
                when[field] = _resolve_destination_value(
                    when[field],
                    sets,
                    rule_id=str(rule.get("id", f"rules[{index}]")),
                    field=field,
                )
        resolved_rules.append({**rule, "when": when})
    return {**raw, "rules": resolved_rules}


def _resolve_destination_value(
    value: Any,
    sets: Mapping[str, tuple[str, ...]],
    *,
    rule_id: str,
    field: str,
) -> Any:
    if isinstance(value, str):
        if value not in sets:
            known = ", ".join(sorted(sets)) or "none"
            raise PolicyConfigError(
                f"rule {rule_id!r} {field} references unknown destination set "
                f"{value!r} (known: {known})"
            )
        return list(sets[value])
    if isinstance(value, list):
        return value
    raise PolicyConfigError(
        f"rule {rule_id!r} {field} must be a list of destinations or a named "
        f"set, got {type(value).__name__}"
    )
