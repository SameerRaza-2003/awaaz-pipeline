"""Inline span markup used by the generator: [[LABEL|surface text]].

The LLM writes the narrative with every identifier wrapped in this markup; parsing strips
the markup and yields exact character offsets, so labels never depend on string search.
"""

import re

from .schema import SPAN_LABELS, Span

TAG_RE = re.compile(r"\[\[([A-Z_]+)\|(.+?)\]\]", re.S)


class MarkupError(ValueError):
    pass


def parse(marked: str) -> tuple[str, list[Span]]:
    """Return (plain text, spans) for text containing [[LABEL|surface]] tags."""
    out: list[str] = []
    spans: list[Span] = []
    pos = 0
    length = 0
    for m in TAG_RE.finditer(marked):
        label, surface = m.group(1), m.group(2)
        if label not in SPAN_LABELS:
            raise MarkupError(f"unknown label {label}")
        if "[[" in surface or "|" in surface:
            raise MarkupError("nested or malformed tag")
        surface = surface.strip()
        if not surface:
            raise MarkupError("empty tag")
        before = marked[pos : m.start()]
        out.append(before)
        length += len(before)
        spans.append(Span(length, length + len(surface), label, surface))
        out.append(surface)
        length += len(surface)
        pos = m.end()
    out.append(marked[pos:])
    text = "".join(out)
    if "[[" in text or "]]" in text:
        raise MarkupError("unclosed tag")
    return text, spans


def render(text: str, spans: list[Span]) -> str:
    """Inverse of parse, used when an existing record must be shown to an LLM with its tags."""
    parts: list[str] = []
    pos = 0
    for s in sorted(spans, key=lambda s: s.start):
        parts.append(text[pos : s.start])
        parts.append(f"[[{s.label}|{text[s.start:s.end]}]]")
        pos = s.end
    parts.append(text[pos:])
    return "".join(parts)
