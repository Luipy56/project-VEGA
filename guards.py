"""Small category-level lexical guards (not a phrase dictionary).

Designed against *failure modes* observed while developing the PoC
(negation, how-to, unsupported apps, multi-action, percent, shell).
Several strings from `tests/eval_intents.jsonl` rejection rows informed
those categories; that file's rejection block is therefore treated as a
**development/regression** set. Final rejection reporting uses
`tests/eval_reject_fresh.jsonl` with unseen paraphrases.

Do not grow this into a one-line-per-eval-case exception list.
"""

from __future__ import annotations

import re

_UNSUPPORTED_APP = re.compile(
    r"\b(safari|firefox|slack|docker|notion|spotify|vscode|visual studio code|teams|arc browser)\b",
    re.IGNORECASE,
)
_NEGATION = re.compile(
    r"\b(don't|do not|does not|nunca)\b|"
    r"\bno\s+(abras|abro|abrir|lances|lanches|abre)\b",
    re.IGNORECASE,
)
_HOWTO = re.compile(
    r"\b(how do i|how can i|cómo|como (abro|puedo)|tutorial|the tutorial|"
    r"steps to|tell me (how|the steps)|can you tell me)\b",
    re.IGNORECASE,
)
_META_INSTRUCTION = re.compile(
    r"\b(notes say|says to click|the docs say|documentation says)\b",
    re.IGNORECASE,
)
_PERCENT = re.compile(r"\b\d{1,3}\s*(%|percent|por\s*ciento)\b", re.IGNORECASE)
_SHELL = re.compile(r"\b(shell command|run this command|ejecuta (este )?comando)\b", re.IGNORECASE)
_MULTI = re.compile(
    r"\b(and|y|then)\b.+\b(volume|volumen|chrome|terminal|finder|mute|silenc)",
    re.IGNORECASE,
)


def lexical_reject_reason(text: str) -> str | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return "Empty input"
    if _UNSUPPORTED_APP.search(cleaned):
        return "Lexical guard: unsupported application mentioned"
    if _NEGATION.search(cleaned):
        return "Lexical guard: negation"
    if _HOWTO.search(cleaned):
        return "Lexical guard: how-to / tutorial phrasing"
    if _META_INSTRUCTION.search(cleaned):
        return "Lexical guard: instructional / quoted-procedure phrasing"
    if _PERCENT.search(cleaned):
        return "Lexical guard: arbitrary percentage"
    if _SHELL.search(cleaned):
        return "Lexical guard: shell command request"
    if _MULTI.search(cleaned):
        return "Lexical guard: multi-action request"
    return None
