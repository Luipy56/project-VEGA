"""Speech-safe text contract: display vs speakable channels."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


CHANNEL_PROVISIONAL = "provisional"
CHANNEL_FINAL = "final"
CHANNEL_ACK = "acknowledgement"
CHANNEL_TOOL = "tool_status"


_CODE_FENCE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
_INLINE_CODE = re.compile(r"`([^`]+)`")
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
_MD_BOLD = re.compile(r"(\*\*|__)(.*?)\1")
_MD_ITALIC = re.compile(r"(\*|_)(.*?)\1")
_MD_HEADING = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_HTML_TAG = re.compile(r"<[^>]+>")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"\'\(])")


_ELLIPSIS = re.compile(r"\.{3,}|…+")
_BARE_LIST_MARK = re.compile(r"(?m)^\s*([-*•]|\d+[.)])\s+")

# Prefer coherent spoken phrases over one-sentence micro-chunks.
_MIN_PHRASE_CHARS = 90
_MAX_PHRASE_CHARS = 220


def strip_for_speech(text: str) -> str:
    """Remove Markdown / code / markup that must not be read literally."""
    s = text or ""
    s = _CODE_FENCE.sub(" ", s)
    s = _MD_IMAGE.sub(r"\1", s)
    s = _MD_LINK.sub(r"\1", s)
    s = _INLINE_CODE.sub(r"\1", s)
    s = _MD_BOLD.sub(r"\2", s)
    s = _MD_ITALIC.sub(r"\2", s)
    s = _MD_HEADING.sub("", s)
    s = _HTML_TAG.sub(" ", s)
    s = _BARE_LIST_MARK.sub("", s)
    s = s.replace("*", " ").replace("#", " ").replace("|", " ")
    s = _ELLIPSIS.sub(". ", s)
    s = _MULTI_SPACE.sub(" ", s)
    return s.strip()



_IDENTITY_ASK = re.compile(
    r"(?i)\b("
    r"who are you|what(?:'s| is) your name|what are you|"
    r"qui[eé]n eres|c[oó]mo te llamas|qu[eé] eres"
    r")\b"
)

# Leading instruction-echo openers parroted from the voice contract / system prompt.
_ROLE_ECHO_LEAD = re.compile(
    r"(?is)^\s*("
    r"(?:I am|I'm)\s+VEGA\b[^.!?]{0,160}(?:speak\w*|text-to-speech|TTS|voice assistant)[^.!?]*[.!?]\s*"
    r"|"
    r"As (?:your )?(?:local )?(?:macOS )?voice assistant[^.!?]*[.!?]\s*"
    r")+"
)

_ROLE_ECHO_TRAIL = re.compile(
    r"(?is)\s*I will speak this aloud(?:\s+if you ask me to repeat it)?[.!]?\s*$"
)


def user_asks_identity(user_text: str) -> bool:
    """True when the user is asking who/what VEGA is."""
    return bool(_IDENTITY_ASK.search(user_text or ""))


def strip_role_instruction_echo(text: str, *, user_text: str = "") -> str:
    """Remove parroted identity/TTS-contract prose from an accepted answer.

    Applied to the authoritative answer before both Aqua display and TTS so the
    channels stay aligned. Does not run when the user asks who VEGA is.
    """
    s = (text or "").strip()
    if not s:
        return ""
    if user_asks_identity(user_text):
        return s
    prev = None
    while prev != s:
        prev = s
        s2 = _ROLE_ECHO_LEAD.sub("", s).strip()
        s2 = _ROLE_ECHO_TRAIL.sub("", s2).strip()
        s = s2
    return s


def sanitize_tts_utterance(text: str) -> str:
    """Final gate before TTS: structural cleanup only.

    Never delete legitimate English vocabulary (including "else") or model
    names (including "Qwen" / "Qwen3") based on spelling. Drop only empty or
    punctuation-only fragments that cannot be spoken usefully. Keep numeric
    utterances (digit readback) instead of discarding them.
    """
    s = strip_for_speech(text)
    if not s:
        return ""
    letters = sum(1 for ch in s if ch.isalpha())
    digits = sum(1 for ch in s if ch.isdigit())
    if letters < 1 and digits < 1:
        return ""
    if letters < 1 and digits >= 1:
        from context.literal_say import expand_digit_readback

        readback = expand_digit_readback(s)
        if readback:
            return readback
    return s


def split_speakable_sentences(buffer: str) -> tuple[list[str], str]:
    """Pop complete sentences; return (sentences, remainder)."""
    raw = buffer or ""
    if not raw.strip():
        return [], ""
    parts = _SENTENCE_END.split(raw)
    if len(parts) == 1:
        if "\n" in raw:
            lines = raw.split("\n")
            done = [ln.strip() for ln in lines[:-1] if ln.strip()]
            rem = lines[-1]
            return done, rem
        return [], raw
    *complete, rem = parts
    sentences = [p.strip() for p in complete if p.strip()]
    return sentences, rem


def coalesce_speakable_phrases(
    sentences: list[str],
    *,
    min_chars: int = _MIN_PHRASE_CHARS,
    max_chars: int = _MAX_PHRASE_CHARS,
) -> list[str]:
    """Merge short adjacent sentences to reduce inter-chunk TTS pauses."""
    out: list[str] = []
    buf = ""
    for raw in sentences:
        s = (raw or "").strip()
        if not s:
            continue
        if not buf:
            buf = s
            continue
        joined = f"{buf} {s}".strip()
        if len(buf) < min_chars and len(joined) <= max_chars:
            buf = joined
            continue
        out.append(buf)
        buf = s
    if buf:
        out.append(buf)
    return out


@dataclass
class SpeechSafeState:
    """Tracks display vs speech-authorized text for one turn.

    Provisional text (before FinalResultEvent / between tool steps) is buffered
    and is never speech-authorized until the final-result marker fires.
    """

    display_text: str = ""
    final_answer_text: str = ""
    spoken_text: str = ""
    provisional_text: str = ""
    pending_buffer: str = ""
    final_active: bool = False
    speech_buffer: str = ""
    spoken_chunks: list[str] = field(default_factory=list)
    # Text that finished audible playback (not merely queued/synthesized).
    committed_chunks: list[str] = field(default_factory=list)
    committed_text: str = ""
    # Short phrase held across stream pops so soft budgets are not burned.
    phrase_hold: str = ""

    def on_tool_boundary(self) -> None:
        self.pending_buffer = ""
        self.provisional_text = ""
        self.final_active = False

    def on_text_chunk(self, chunk: str, *, authorized_final: bool) -> str:
        """Append chunk. Returns text newly authorized for display/speech."""
        if not chunk:
            return ""
        if authorized_final or self.final_active:
            self.final_active = True
            self.display_text += chunk
            self.final_answer_text += chunk
            self.speech_buffer += chunk
            return chunk
        self.pending_buffer += chunk
        self.provisional_text += chunk
        return ""

    def on_final_result_marker(self) -> str:
        """Authorize buffered text that arrived with/just before FinalResultEvent."""
        self.final_active = True
        flushed = self.pending_buffer
        self.pending_buffer = ""
        self.provisional_text = ""
        if flushed:
            self.display_text += flushed
            self.final_answer_text += flushed
            self.speech_buffer += flushed
        return flushed

    def _authorize_phrases(
        self, sentences: list[str], *, final: bool = False
    ) -> list[str]:
        batch = list(sentences)
        if self.phrase_hold:
            batch = [self.phrase_hold, *batch]
            self.phrase_hold = ""
        phrases = coalesce_speakable_phrases(batch)
        # Hold a trailing short phrase for the next pop (streaming), unless flushing.
        if not final and phrases and len(phrases[-1]) < _MIN_PHRASE_CHARS:
            self.phrase_hold = phrases.pop()
        out: list[str] = []
        for s in phrases:
            s = sanitize_tts_utterance(s)
            if not s or s in self.spoken_chunks:
                continue
            if self.spoken_text.endswith(s):
                continue
            self.spoken_chunks.append(s)
            self.spoken_text = (self.spoken_text + " " + s).strip()
            out.append(s)
        return out

    def pop_speech_sentences(self) -> list[str]:
        cleaned = strip_for_speech(self.speech_buffer)
        sentences, rem = split_speakable_sentences(cleaned)
        if not sentences:
            return []
        self.speech_buffer = rem
        return self._authorize_phrases(sentences, final=False)

    def flush_remaining_speech(self) -> list[str]:
        raw = f"{self.phrase_hold} {self.speech_buffer}".strip()
        self.phrase_hold = ""
        self.speech_buffer = ""
        tail = sanitize_tts_utterance(raw)
        if not tail:
            return []
        if tail in self.spoken_chunks or self.spoken_text.endswith(tail):
            return []
        # One remaining phrase - do not micro-split on flush.
        self.spoken_chunks.append(tail)
        self.spoken_text = (self.spoken_text + " " + tail).strip()
        return [tail]

    def note_committed(self, text: str) -> None:
        """Record text that finished playback (authoritative for conflict logs)."""
        s = sanitize_tts_utterance(text or "")
        if not s:
            return
        if s in self.committed_chunks:
            return
        self.committed_chunks.append(s)
        self.committed_text = (self.committed_text + " " + s).strip()

    def coverage_text(self) -> str:
        """Prefer authorized speech plan; fall back to committed playback."""
        return (self.spoken_text or self.committed_text or "").strip()

    def unspoken_remainder(self, model_output: str) -> str:
        """Return accepted answer text not yet covered by the speech plan.

        Uses authorized/queued spoken_text so complete() does not re-enqueue a
        prefix that is already mid-synthesis. committed_text is for divergence
        logs and material-conflict decisions.
        """
        full = sanitize_tts_utterance(strip_for_speech(model_output or ""))
        if not full:
            return ""
        spoken = sanitize_tts_utterance(self.coverage_text())
        if not spoken:
            return full
        if full.startswith(spoken):
            return full[len(spoken) :].strip()
        # If spoken is a prefix ignoring whitespace drift, take the rest from full.
        compact_full = re.sub(r"\s+", " ", full).strip()
        compact_spoken = re.sub(r"\s+", " ", spoken).strip()
        if compact_full.startswith(compact_spoken):
            spoken_words = compact_spoken.split()
            full_words = compact_full.split()
            if len(full_words) > len(spoken_words):
                return " ".join(full_words[len(spoken_words) :]).strip()
            return ""
        # Punctuation / markup cleanup drift: longest shared word prefix.
        spoken_words = compact_spoken.split()
        full_words = compact_full.split()
        i = 0
        while i < len(spoken_words) and i < len(full_words) and spoken_words[i] == full_words[i]:
            i += 1
        if i >= max(1, len(spoken_words) // 2):
            return " ".join(full_words[i:]).strip()
        return ""

    def reconcile_final(self, model_output: str) -> None:
        """Canonical final answer is result.output when present."""
        out = model_output or ""
        if not out:
            return
        self.final_answer_text = out
        norm_d = self.display_text.replace("\r\n", "\n").rstrip("\n")
        norm_o = out.replace("\r\n", "\n").rstrip("\n")
        if norm_d != norm_o:
            # Prefer the agent graph final output over raw stream concat.
            self.display_text = out

    def speech_plan_diverges(self, model_output: str) -> bool:
        """True when final answer does not extend the already planned speech."""
        full = sanitize_tts_utterance(strip_for_speech(model_output or ""))
        spoken = sanitize_tts_utterance(self.coverage_text())
        if not spoken or not full:
            return False
        if full.startswith(spoken):
            return False
        compact_full = re.sub(r"\s+", " ", full).strip()
        compact_spoken = re.sub(r"\s+", " ", spoken).strip()
        if compact_full.startswith(compact_spoken):
            return False
        spoken_words = compact_spoken.split()
        full_words = compact_full.split()
        i = 0
        while i < len(spoken_words) and i < len(full_words) and spoken_words[i] == full_words[i]:
            i += 1
        # Material conflict: less than half of planned words still match.
        return i < max(1, len(spoken_words) // 2)
