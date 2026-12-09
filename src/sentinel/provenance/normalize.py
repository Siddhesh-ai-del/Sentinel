"""Unicode-aware normalization with an origin map back to the original text.

The normalized form used for matching is NFC, then casefold, then whitespace
collapse. Because casefolding can expand a character (``ß`` -> ``ss``),
NFC can compose it with its neighbours (``e`` + combining acute -> ``é``) and
whitespace runs collapse to one space, the normalized string has different
length than the original. :class:`NormalizedView` keeps, for every normalized
character, the span of original characters it came from, so a match found in
normalized space can be reported with exact offsets in the original text.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

# NFC composition only rewrites characters near the insertion point (a base
# character plus its combining marks). Normalizing a bounded window keeps the
# mapping exact for practical text while staying linear in the input length.
_NFC_WINDOW = 64


@dataclass(frozen=True, slots=True)
class NormalizedView:
    """A normalized string plus the origin span of each normalized character."""

    text: str
    origin: tuple[tuple[int, int], ...]

    def origin_span(self, start: int, end: int) -> tuple[int, int]:
        """Map a non-empty ``[start, end)`` range in normalized space to original offsets."""
        if not 0 <= start < end <= len(self.text):
            raise IndexError(
                f"normalized span [{start}, {end}) is outside [0, {len(self.text)})"
            )
        return self.origin[start][0], self.origin[end - 1][1]


def _common_prefix_length(left: str, right: str) -> int:
    limit = min(len(left), len(right))
    index = 0
    while index < limit and left[index] == right[index]:
        index += 1
    return index


def normalized_view(text: str) -> NormalizedView:
    """Return the normalized form of ``text`` together with its origin map."""
    chars: list[str] = []
    origin: list[tuple[int, int]] = []
    for index, char in enumerate(text):
        for folded in char.casefold():
            window = "".join(chars[-_NFC_WINDOW:])
            composed = unicodedata.normalize("NFC", window + folded)
            prefix = _common_prefix_length(window, composed)
            base = len(chars) - len(window)
            replaced = origin[base + prefix :]
            del chars[base + prefix :]
            del origin[base + prefix :]
            low = min([index, *(span[0] for span in replaced)])
            for piece in composed[prefix:]:
                chars.append(piece)
                origin.append((low, index + 1))

    collapsed_chars: list[str] = []
    collapsed_origin: list[tuple[int, int]] = []
    for char, span in zip(chars, origin):
        if char.isspace():
            if collapsed_chars and collapsed_chars[-1] == " ":
                low, _ = collapsed_origin[-1]
                collapsed_origin[-1] = (low, max(collapsed_origin[-1][1], span[1]))
                continue
            collapsed_chars.append(" ")
            collapsed_origin.append((span[0], span[1]))
        else:
            collapsed_chars.append(char)
            collapsed_origin.append(span)
    return NormalizedView("".join(collapsed_chars), tuple(collapsed_origin))


def normalize_text(text: str) -> str:
    """Return only the normalized form of ``text`` (NFC, casefold, collapsed whitespace)."""
    return normalized_view(text).text
