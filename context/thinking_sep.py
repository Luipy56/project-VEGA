"""Separate model reasoning from user-facing assistant text.

Handles Ollama/Qwen thinking parts that arrive as structured fields (preferred)
or as structural ``<think>`` / ``</think>`` tags inside text streams (misrouted).
Uses a small state machine so tags split across chunk boundaries stay correct.
Does not strip arbitrary user-quoted words that merely look similar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Structural markers only (full tag tokens). Not a free-form blacklist.
_OPEN_TAGS = ("<think>", "<thinking>", "<reasoning>")
_CLOSE_TAGS = ("</think>", "</thinking>", "</reasoning>")
_OPEN_TAGS_EXTRA = ("<|think|>", "<|redacted_thinking|>")
_CLOSE_TAGS_EXTRA = ("</|think|>", "<|/redacted_thinking|>", "<|/think|>")

_ALL_OPEN = tuple(sorted(set(_OPEN_TAGS + _OPEN_TAGS_EXTRA), key=len, reverse=True))
_ALL_CLOSE = tuple(sorted(set(_CLOSE_TAGS + _CLOSE_TAGS_EXTRA), key=len, reverse=True))

_DUP_PARA = re.compile(r"\n{2,}")


def _startswith_tag(buf: str, tags: tuple[str, ...]) -> str | None:
    low = buf.casefold()
    for tag in tags:
        if low.startswith(tag.casefold()):
            return tag
    return None


def _partial_tag_prefix(buf: str, tags: tuple[str, ...]) -> bool:
    """True when buf is a non-empty proper prefix of some tag (hold for next chunk)."""
    if not buf or not buf.startswith("<"):
        return False
    low = buf.casefold()
    for tag in tags:
        t = tag.casefold()
        if t.startswith(low) and low != t:
            return True
    return False


@dataclass
class ThinkingStreamFilter:
    """Incremental filter for streamed assistant text."""

    in_thinking: bool = False
    _hold: str = ""
    visible: str = ""
    thinking: str = ""
    saw_structural_tags: bool = False

    def push(self, chunk: str) -> str:
        """Ingest a text chunk; return newly visible (non-thinking) text only."""
        if not chunk:
            return ""
        buf = self._hold + chunk
        self._hold = ""
        out: list[str] = []
        i = 0
        while i < len(buf):
            rest = buf[i:]
            if not self.in_thinking:
                open_tag = _startswith_tag(rest, _ALL_OPEN)
                if open_tag:
                    self.in_thinking = True
                    self.saw_structural_tags = True
                    i += len(open_tag)
                    continue
                # Orphan close tag (model put answer then </think>) - drop it.
                close_orphan = _startswith_tag(rest, _ALL_CLOSE)
                if close_orphan:
                    self.saw_structural_tags = True
                    i += len(close_orphan)
                    continue
                if _partial_tag_prefix(rest, _ALL_OPEN + _ALL_CLOSE):
                    self._hold = rest
                    break
                lt = rest.find("<")
                if lt < 0:
                    out.append(rest)
                    i = len(buf)
                    break
                if lt > 0:
                    out.append(rest[:lt])
                    i += lt
                    continue
                # '<' but not a known open tag - emit one char.
                out.append(rest[0])
                i += 1
                continue
            close_tag = _startswith_tag(rest, _ALL_CLOSE)
            if close_tag:
                self.in_thinking = False
                self.saw_structural_tags = True
                i += len(close_tag)
                continue
            if _partial_tag_prefix(rest, _ALL_CLOSE):
                self._hold = rest
                break
            lt = rest.find("<")
            if lt < 0:
                self.thinking += rest
                i = len(buf)
                break
            if lt > 0:
                self.thinking += rest[:lt]
                i += lt
                continue
            self.thinking += rest[0]
            i += 1
        piece = "".join(out)
        if piece:
            self.visible += piece
        return piece

    def finish(self) -> str:
        """Flush hold. Trailing unclosed thinking is discarded (not shown)."""
        if self._hold and not self.in_thinking:
            if not _partial_tag_prefix(self._hold, _ALL_OPEN + _ALL_CLOSE):
                self.visible += self._hold
                piece = self._hold
                self._hold = ""
                return piece
        self._hold = ""
        return ""


def extract_visible_answer(text: str) -> str:
    """Return user-facing text from a complete model string."""
    raw = text or ""
    if not raw:
        return ""
    filt = ThinkingStreamFilter()
    visible = filt.push(raw)
    visible += filt.finish()
    cleaned = visible.strip()
    if cleaned:
        return _dedupe_repeated_blocks(cleaned)
    if filt.saw_structural_tags or filt.in_thinking:
        return ""
    return _dedupe_repeated_blocks(raw.strip())


def _dedupe_repeated_blocks(text: str) -> str:
    """Collapse accidental identical back-to-back paragraphs (stream + final echo)."""
    parts = [p.strip() for p in _DUP_PARA.split(text) if p.strip()]
    if len(parts) < 2:
        return text.strip()
    out: list[str] = []
    prev = None
    for p in parts:
        if prev is not None and p == prev:
            continue
        out.append(p)
        prev = p
    return "\n\n".join(out)
