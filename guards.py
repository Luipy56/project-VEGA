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


_NEW_WINDOW_CUE = re.compile(
    r"(\b(new|another)\b.{0,24}\b(window|windows)\b)"
    r"|(\b(window|windows)\b.{0,24}\b(new|another)\b)"
    r"|(\b(nueva|nuevo|otra|otro)\b.{0,24}\bventana(s)?\b)"
    r"|(\bventana(s)?\b.{0,24}\b(nueva|nuevo|otra|otro)\b)"
    r"|\bnew\s+window\b|\banother\s+window\b|\bventana\s+nueva\b",
    re.IGNORECASE | re.DOTALL,
)

_CHROME_CUE = re.compile(r"\b(chrome|google\s+chrome)\b", re.IGNORECASE)
_TERMINAL_CUE = re.compile(r"\bterminal\b", re.IGNORECASE)


def has_new_window_cue(text: str) -> bool:
    return bool(_NEW_WINDOW_CUE.search(text or ""))


def remap_new_window_without_cue(choice: str, text: str) -> str | None:
    """Demote *_new_window without a new-window cue.

    - App cue present → corresponding *_open
    - Otherwise → unknown (reject magnet on garbage / non-app phrases)

    Category-level correction for a known failure mode. Returns new id or None.
    """
    if choice not in {"chrome_new_window", "terminal_new_window"}:
        return None
    if has_new_window_cue(text):
        return None
    if choice == "chrome_new_window":
        return "chrome_open" if _CHROME_CUE.search(text or "") else "unknown"
    return "terminal_open" if _TERMINAL_CUE.search(text or "") else "unknown"



_ACTION_TARGET = re.compile(
    r"\b("
    r"terminal|chrome|google\s+chrome|finder|el\s+finder|"
    r"volume|volumen|mute|silenci"
    r")\b",
    re.IGNORECASE,
)

# Clear imperative / show commands (English + Spanish).
_IMPERATIVE_ACTION = re.compile(
    r"^\s*(?:"
    r"open|launch|start|focus|bring\s+up|show(?:\s+me)?|switch\s+to|"
    r"abre|abra|abrir|lanza|lanzar|pon(?:\s+delante)?|"
    r"muéstrame|muestrame|ensena|enseña|"
    r"mute|silencia|silence|"
    r"(?:turn|set)\s+(?:the\s+)?(?:volume|sound)\s+(?:up|down)|"
    r"(?:turn|volume)\s+up|(?:turn|volume)\s+down|"
    r"sube(?:\s+el)?\s+volumen|baja(?:\s+el)?\s+volumen|"
    r"aumenta(?:\s+el)?\s+volumen|reduce(?:\s+el)?\s+volumen"
    r")\b",
    re.IGNORECASE,
)

# Questions / offers / hypotheticals about capabilities (not commands).
_NON_COMMAND_ACTION_TALK = re.compile(
    r"(?:"
    r"\?"
    r"|(^\s*(?:would|could|should|can|do|does|did|what|why|how|when|who|which)\b)"
    r"|(^\s*(?:quieres|querr[ií]as|podr[ií]as|puedes|puedo|qu[eé]|c[oó]mo|por\s+qu[eé])\b)"
    r"|(\bwould you like\b|\bdo you want\b|\bdo you need\b)"
    r"|(\bte\s+gustar[ií]a\b|\bquieres\s+que\b|\bte\s+doy\b|\bte\s+d[eé]\b)"
    r"|(\baccess to\b|\bacceso al?\b|\bgive you access\b|\bdar(?:te)?\s+acceso\b)"
    r"|(\bwhat could you\b|\bqu[eé] podr[ií]as\b|\bif you (?:had|have)\b)"
    r"|(\bwould it (?:be|help)\b|\bhave access\b)"
    r"|(\bi\s+(?:need|want|wish)\b|\bnecesito\b|\bquiero\b|\bme\s+gustar[ií]a\b)"
    r")",
    re.IGNORECASE | re.MULTILINE,
)


_VOLUME_ACTION_CUE = re.compile(
    r"\b("
    r"volume|volumen|mute|silenci|sound|audio|"
    r"sube|baja|aumenta|reduce|turn\s+up|turn\s+down"
    r")\b",
    re.IGNORECASE,
)

_VOLUME_INTENTS = frozenset({"volume_up", "volume_down", "volume_mute"})


def demote_action_on_status_question(choice: str, text: str) -> str | None:
    """Demote local-action choices that are clearly Mac status questions.

    Category-level correction: telemetry / health questions belong on the
    LLM + host Mac-tool path, never on Laya UI actions such as volume_up.
    """
    cleaned = (text or "").strip()
    if not cleaned or not choice:
        return None
    try:
        from context.mac_tool_routing import select_mac_awareness_tool
    except Exception:
        select_mac_awareness_tool = None  # type: ignore[assignment]
    if select_mac_awareness_tool is not None and select_mac_awareness_tool(cleaned):
        return "unknown"
    if choice in _VOLUME_INTENTS and not _VOLUME_ACTION_CUE.search(cleaned):
        return "unknown"
    if choice in _VOLUME_INTENTS and "?" in cleaned and not _IMPERATIVE_ACTION.match(cleaned):
        return "unknown"
    return None


def action_intent_reject_reason(text: str) -> str | None:
    """Reject capability talk / hypotheticals that must not run local tools.

    Category-level policy: discussing or asking about an action is not a
    command. Explicit imperatives (Open Terminal / Abre Terminal) pass.
    Ambiguous shapes fall through to the LLM path (no side effects).
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    if not _ACTION_TARGET.search(cleaned):
        return None
    if _IMPERATIVE_ACTION.match(cleaned) and "?" not in cleaned:
        return None
    if _NON_COMMAND_ACTION_TALK.search(cleaned):
        return "Lexical guard: conversational or hypothetical action reference"
    if not _IMPERATIVE_ACTION.match(cleaned):
        return "Lexical guard: non-command reference to a local action"
    return None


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
    action_talk = action_intent_reject_reason(cleaned)
    if action_talk:
        return action_talk
    # Mac telemetry / health questions are not local UI actions.
    try:
        from context.mac_tool_routing import select_mac_awareness_tool

        if select_mac_awareness_tool(cleaned):
            return "Lexical guard: Mac status question (not a local action)"
    except Exception:
        pass
    return None
