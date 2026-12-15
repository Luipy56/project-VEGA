"""Ollaya client, catalogue conversion, and decision validation."""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from guards import (
    demote_action_on_status_question,
    lexical_reject_reason,
    remap_new_window_without_cue,
)


SUPPORTED_ACTIONS = frozenset(
    {
        "chrome_open",
        "chrome_new_window",
        "terminal_open",
        "terminal_new_window",
        "finder_open",
        "volume_up",
        "volume_down",
        "volume_mute",
    }
)

REJECTION_CHOICES = frozenset({"unknown", "unsupported_app", "meta_or_negation"})
ALL_CHOICES = SUPPORTED_ACTIONS | REJECTION_CHOICES


@dataclass
class DecisionResult:
    status: str  # accepted | rejected | error
    intent: str | None
    model_score: float | None  # probabilities[selected]
    confidence: float | None  # API confidence (details only)
    reason: str
    raw: dict[str, Any] | None
    decide_ms: float
    server_eval_ms: float | None
    state_truncated: bool = False


def load_intents(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    ids = [item["id"] for item in data["intents"]]
    if set(ids) != ALL_CHOICES:
        missing = ALL_CHOICES - set(ids)
        extra = set(ids) - ALL_CHOICES
        raise ValueError(f"intents.json mismatch; missing={missing} extra={extra}")
    return data


def _criteria_text(item: dict[str, Any]) -> str:
    """Send description plus compact examples — Laya only sees criteria strings."""
    desc = str(item.get("description") or "").strip()
    examples = item.get("examples") or []
    if not isinstance(examples, list):
        return desc
    cleaned = [str(x).strip() for x in examples if str(x).strip()]
    if not cleaned:
        return desc
    # Cap length so large catalogues still fit context.
    shown = cleaned[:8]
    return f"{desc} Examples: {'; '.join(shown)}."


def build_questions(catalogue: dict[str, Any]) -> dict[str, Any]:
    qid = catalogue["question_id"]
    criteria = {item["id"]: _criteria_text(item) for item in catalogue["intents"]}
    questions = {
        qid: {
            "type": "choice",
            "instructions": catalogue["instructions"],
            "criteria": criteria,
        }
    }
    # Optional second typed guard (noul): clear single supported command?
    guard = catalogue.get("actionable_noul")
    if isinstance(guard, dict) and guard.get("id"):
        questions[str(guard["id"])] = {
            "type": "noul",
            "instructions": guard.get(
                "instructions",
                "The user is issuing one clear supported macOS command.",
            ),
            "criteria": guard.get(
                "criteria",
                {
                    "true": "One clear supported action command",
                    "false": "Question, negation, multi-step, unsupported app, or non-action",
                },
            ),
        }
    return questions


class OllayaClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: float,
        acceptance_threshold: float,
        catalogue: dict[str, Any],
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.acceptance_threshold = acceptance_threshold
        self.catalogue = catalogue
        self.questions = build_questions(catalogue)
        self.question_id = catalogue["question_id"]
        guard = catalogue.get("actionable_noul") or {}
        self.actionable_id = str(guard.get("id") or "") or None
        self.actionable_threshold = float(
            guard.get("threshold", acceptance_threshold)
        )
        self.score_temperature = float(catalogue.get("score_temperature", 1.0))

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any] | str:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        # Bypass environment proxies for loopback.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=self.timeout_seconds) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            if "application/json" in ctype or raw.startswith("{"):
                return json.loads(raw)
            return raw

    def reachable(self) -> tuple[bool, str]:
        try:
            text = self._request("GET", "/")
            if isinstance(text, str) and "Ollaya" in text:
                return True, text.strip()
            if isinstance(text, dict):
                return True, "ok"
            return True, str(text)[:80]
        except Exception as exc:  # noqa: BLE001 — surface any transport failure
            return False, str(exc)

    def model_available(self) -> tuple[bool, str]:
        try:
            payload = self._request("GET", "/api/tags")
            if not isinstance(payload, dict):
                return False, "unexpected /api/tags response"
            names = sorted(
                {
                    (m.get("name") or m.get("model") or "")
                    for m in payload.get("models", [])
                    if (m.get("name") or m.get("model"))
                }
            )
            if self.model in names:
                return True, self.model
            return False, f"{self.model} not in local tags ({names[:8]})"
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def decide(self, text: str) -> DecisionResult:
        cleaned = (text or "").strip()
        if not cleaned:
            return DecisionResult(
                status="rejected",
                intent=None,
                model_score=None,
                confidence=None,
                reason="Empty input",
                raw=None,
                decide_ms=0.0,
                server_eval_ms=None,
            )

        guard_reason = lexical_reject_reason(cleaned)
        if guard_reason:
            return DecisionResult(
                status="rejected",
                intent=None,
                model_score=None,
                confidence=None,
                reason=guard_reason,
                raw=None,
                decide_ms=0.0,
                server_eval_ms=None,
            )

        body = {
            "model": self.model,
            "state": cleaned,
            "questions": self.questions,
        }
        t0 = time.perf_counter()
        try:
            payload = self._request("POST", "/api/decide", body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                err = json.loads(detail)
                msg = f"{err.get('code', 'HTTP')}: {err.get('error', detail)}"
            except json.JSONDecodeError:
                msg = f"HTTP {exc.code}: {detail[:200]}"
            return DecisionResult(
                status="error",
                intent=None,
                model_score=None,
                confidence=None,
                reason=msg,
                raw=None,
                decide_ms=(time.perf_counter() - t0) * 1000,
                server_eval_ms=None,
            )
        except Exception as exc:  # noqa: BLE001
            return DecisionResult(
                status="error",
                intent=None,
                model_score=None,
                confidence=None,
                reason=str(exc),
                raw=None,
                decide_ms=(time.perf_counter() - t0) * 1000,
                server_eval_ms=None,
            )
        decide_ms = (time.perf_counter() - t0) * 1000

        if not isinstance(payload, dict):
            return DecisionResult(
                status="rejected",
                intent=None,
                model_score=None,
                confidence=None,
                reason="Non-object decide response",
                raw=None,
                decide_ms=decide_ms,
                server_eval_ms=None,
            )

        state_truncated = bool(payload.get("state_truncated"))
        server_eval_ms = None
        if isinstance(payload.get("eval_duration"), (int, float)):
            server_eval_ms = float(payload["eval_duration"]) / 1_000_000.0  # ns → ms

        if state_truncated:
            return DecisionResult(
                status="rejected",
                intent=None,
                model_score=None,
                confidence=None,
                reason="State truncated by server",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
                state_truncated=True,
            )

        answers = payload.get("answers")
        if not isinstance(answers, dict) or self.question_id not in answers:
            return DecisionResult(
                status="rejected",
                intent=None,
                model_score=None,
                confidence=None,
                reason="Missing intent answer",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        if self.actionable_id:
            guard_ans = answers.get(self.actionable_id)
            if not isinstance(guard_ans, dict) or guard_ans.get("type") != "noul":
                return DecisionResult(
                    status="rejected",
                    intent=None,
                    model_score=None,
                    confidence=None,
                    reason="Missing actionable noul answer",
                    raw=payload,
                    decide_ms=decide_ms,
                    server_eval_ms=server_eval_ms,
                )
            actionable = _finite_or_none(guard_ans.get("noul"))
            if actionable is None or actionable < self.actionable_threshold:
                return DecisionResult(
                    status="rejected",
                    intent=None,
                    model_score=None,
                    confidence=actionable,
                    reason=(
                        "Not a clear supported command"
                        if actionable is None
                        else f"Actionable noul {actionable:.4f} below {self.actionable_threshold:.2f}"
                    ),
                    raw=payload,
                    decide_ms=decide_ms,
                    server_eval_ms=server_eval_ms,
                )

        answer = answers[self.question_id]
        if not isinstance(answer, dict) or answer.get("type") != "choice":
            return DecisionResult(
                status="rejected",
                intent=None,
                model_score=None,
                confidence=None,
                reason="Unexpected answer type",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        choice = answer.get("choice")
        probs = answer.get("probabilities")
        confidence = answer.get("confidence")
        if isinstance(probs, dict) and probs:
            probs = apply_score_temperature(probs, self.score_temperature)
        if not isinstance(choice, str) or choice not in ALL_CHOICES:
            return DecisionResult(
                status="rejected",
                intent=str(choice) if choice is not None else None,
                model_score=None,
                confidence=_finite_or_none(confidence),
                reason=f"Unknown choice id: {choice!r}",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        remapped_from = None
        remapped = remap_new_window_without_cue(choice, cleaned)
        if remapped is not None:
            remapped_from = choice
            choice = remapped
        demoted = demote_action_on_status_question(choice, cleaned)
        if demoted is not None:
            remapped_from = remapped_from or choice
            choice = demoted
        if not isinstance(probs, dict) or choice not in probs:
            return DecisionResult(
                status="rejected",
                intent=choice,
                model_score=None,
                confidence=_finite_or_none(confidence),
                reason="Missing probability for selected choice",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        model_score = _finite_or_none(probs.get(choice))
        if remapped_from is not None and choice in SUPPORTED_ACTIONS:
            # Demotion corrects the label; keep the original top-option mass for thresholding.
            prior = _finite_or_none(probs.get(remapped_from))
            if prior is not None and (model_score is None or prior > model_score):
                model_score = prior
        conf = _finite_or_none(confidence)
        if model_score is None:
            return DecisionResult(
                status="rejected",
                intent=choice,
                model_score=None,
                confidence=conf,
                reason="Non-finite model score",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        if choice in REJECTION_CHOICES:
            return DecisionResult(
                status="rejected",
                intent=choice,
                model_score=model_score,
                confidence=conf,
                reason=f"Classifier selected {choice}",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        if model_score < self.acceptance_threshold:
            return DecisionResult(
                status="rejected",
                intent=choice,
                model_score=model_score,
                confidence=conf,
                reason=f"Score {model_score:.4f} below threshold {self.acceptance_threshold:.2f}",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        if choice not in SUPPORTED_ACTIONS:
            return DecisionResult(
                status="rejected",
                intent=choice,
                model_score=model_score,
                confidence=conf,
                reason="Choice is not a supported action",
                raw=payload,
                decide_ms=decide_ms,
                server_eval_ms=server_eval_ms,
            )

        return DecisionResult(
            status="accepted",
            intent=choice,
            model_score=model_score,
            confidence=conf,
            reason="Accepted",
            raw=payload,
            decide_ms=decide_ms,
            server_eval_ms=server_eval_ms,
        )


def apply_score_temperature(probs: dict[str, Any], temperature: float) -> dict[str, float]:
    """Temperature-scale a probability dict. Argmax is unchanged for T > 0."""
    if temperature <= 0:
        raise ValueError("temperature must be > 0")
    cleaned = {k: max(float(v), 1e-12) for k, v in probs.items()}
    if abs(temperature - 1.0) < 1e-9:
        total = sum(cleaned.values()) or 1.0
        return {k: v / total for k, v in cleaned.items()}
    logs = {k: math.log(v) / temperature for k, v in cleaned.items()}
    peak = max(logs.values())
    exps = {k: math.exp(v - peak) for k, v in logs.items()}
    z = sum(exps.values()) or 1.0
    return {k: v / z for k, v in exps.items()}


def _finite_or_none(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number
