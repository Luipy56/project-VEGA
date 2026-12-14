#!/usr/bin/env python3
"""Offline Natural Speech Prosody experiment (Voice A). Does NOT change defaults.

Produces A/B/C DOOM RVC WAVs + matching say WAVs and a JSON/MD report.
"""

from __future__ import annotations

import json
import re
import struct
import subprocess
import sys
import time
import wave
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))

LAB = Path.home() / "Library/Caches/vega-voice-lab"
OUT = LAB / "samples" / "prosody_104"
VOICE = "Daniel"

# Long English paragraph with mixed punctuation (commas help; one long run without).
PARAGRAPH = (
    "I am VEGA, your local assistant on Apple Silicon. "
    "Mission status is nominal, memory pressure is within limits, and the voice pipeline is active. "
    "When I speak a long uninterrupted clause without commas the pacing can feel rushed and mechanical "
    "because the synthesizer keeps driving forward until the next hard stop. "
    "By contrast, when I name systems, sensors, and schedules in a list, the commas already create "
    "small natural breaks that are easier to follow. "
    "Please listen for rhythm, breath, and whether the conversion preserves those pauses after RVC."
)

# Voice A RVC params (frozen)
RVC_PARAMS = {
    "index_rate": 0.5,
    "protect": 0.5,
    "filter_radius": 3,
    "pitch": 0,
}


def say_to_wav(text: str, out_wav: Path, *, rate: int | None) -> float:
    """Return wall seconds for say+afconvert (offline generation, not playback)."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    aiff = out_wav.with_suffix(".aiff")
    cmd = ["say", "-v", VOICE]
    if rate is not None:
        cmd.extend(["-r", str(int(rate))])
    cmd.extend(["-o", str(aiff), text])
    t0 = time.perf_counter()
    subprocess.run(cmd, check=True, capture_output=True)
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@48000", str(aiff), str(out_wav)],
        check=True,
        capture_output=True,
    )
    aiff.unlink(missing_ok=True)
    return time.perf_counter() - t0


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def wav_info(path: Path) -> dict:
    with wave.open(str(path), "rb") as w:
        return {
            "frames": w.getnframes(),
            "rate": w.getframerate(),
            "channels": w.getnchannels(),
            "sampwidth": w.getsampwidth(),
            "duration_s": round(w.getnframes() / float(w.getframerate()), 3),
            "bytes": path.stat().st_size,
        }


def read_mono_pcm16(path: Path) -> tuple[list[float], int]:
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 2
        sr = w.getframerate()
        nch = w.getnchannels()
        raw = w.readframes(w.getnframes())
    samples = list(struct.unpack("<" + "h" * (len(raw) // 2), raw))
    if nch > 1:
        samples = samples[::nch]
    # normalize to -1..1
    return [s / 32768.0 for s in samples], sr


def pause_distribution(path: Path, *, silence_db: float = -35.0, min_pause_ms: int = 40) -> dict:
    """Crude energy-gate pause stats on PCM WAV."""
    samples, sr = read_mono_pcm16(path)
    if not samples:
        return {"pauses_ms": [], "pause_count": 0}
    # frame ~10ms
    frame = max(1, int(sr * 0.01))
    thr = 10 ** (silence_db / 20.0)
    energies: list[float] = []
    for i in range(0, len(samples) - frame + 1, frame):
        chunk = samples[i : i + frame]
        rms = (sum(x * x for x in chunk) / len(chunk)) ** 0.5
        energies.append(rms)
    pauses_ms: list[int] = []
    run = 0
    for e in energies:
        if e < thr:
            run += 1
        else:
            if run * 10 >= min_pause_ms:
                pauses_ms.append(run * 10)
            run = 0
    if run * 10 >= min_pause_ms:
        pauses_ms.append(run * 10)
    return {
        "silence_db": silence_db,
        "min_pause_ms": min_pause_ms,
        "pause_count": len(pauses_ms),
        "pauses_ms": pauses_ms,
        "pause_total_ms": sum(pauses_ms),
        "pause_median_ms": sorted(pauses_ms)[len(pauses_ms) // 2] if pauses_ms else 0,
        "pause_max_ms": max(pauses_ms) if pauses_ms else 0,
    }


# --- Prosody planner (experiment only; not wired into production) ---

_ABBREV = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|vs|etc|e\.g|i\.e|U\.S|U\.K|VEGA)\.",
    re.I,
)
_DECIMAL = re.compile(r"\d+\.\d+")
_NUMBER_DOT = re.compile(r"\b\d+\.(?=\s|$)")


def plan_clauses(text: str, *, max_chars: int = 110) -> list[dict]:
    """Split into speakable clauses with pause hints. Deterministic; no LLM."""
    # Protect abbreviations/decimals temporarily
    protected: list[str] = []

    def _protect(m: re.Match[str]) -> str:
        protected.append(m.group(0))
        return f"\x00P{len(protected)-1}\x00"

    work = text
    work = _ABBREV.sub(_protect, work)
    work = _DECIMAL.sub(_protect, work)

    # Primary split on sentence ends, then commas/semicolons/colons
    sentence_bits = re.split(r"(?<=[.!?])\s+", work.strip())
    clauses: list[dict] = []
    for sent in sentence_bits:
        if not sent.strip():
            continue
        parts = re.split(r"(?<=[,;:])\s+", sent)
        # Soft-split long comma-free runs at conjunctions (no meaning change).
        expanded: list[str] = []
        for part in parts:
            if len(part) <= max_chars:
                expanded.append(part)
                continue
            soft = re.split(
                r"\s+(?=(?:and|but|because|until|while|when|which|that)\s+)",
                part,
                flags=re.I,
            )
            if len(soft) == 1:
                mid = len(part) // 2
                sp = part.rfind(" ", 0, mid)
                if sp < 20:
                    sp = part.find(" ", mid)
                if sp > 0:
                    expanded.extend([part[:sp].strip(), part[sp + 1 :].strip()])
                else:
                    expanded.append(part)
            else:
                expanded.extend(s.strip() for s in soft if s.strip())
        buf = ""
        for part in expanded:
            candidate = (buf + " " + part).strip() if buf else part.strip()
            if buf and len(candidate) > max_chars:
                clauses.append(
                    {"text": buf.strip(), "pause_after_ms": 120, "kind": "clause"}
                )
                buf = part.strip()
            else:
                buf = candidate
        if buf.strip():
            pause = 320 if re.search(r"[.!?]\s*$", sent) else 160
            clauses.append(
                {"text": buf.strip(), "pause_after_ms": pause, "kind": "sentence"}
            )


    # Restore protected tokens + normalize pauses between non-final
    out: list[dict] = []
    for i, c in enumerate(clauses):
        t = c["text"]
        for j, orig in enumerate(protected):
            t = t.replace(f"\x00P{j}\x00", orig)
        pause = c["pause_after_ms"]
        # Comma-ended → shorter pause
        if t.rstrip().endswith(","):
            pause = 110
        elif t.rstrip().endswith((";", ":")):
            pause = 160
        elif t.rstrip().endswith((".", "!", "?")):
            pause = 320
        if i == len(clauses) - 1:
            pause = 0
        out.append({"text": t, "pause_after_ms": pause, "kind": c["kind"], "chars": len(t)})
    return out


def write_silence_wav(path: Path, *, ms: int, sr: int = 48000) -> None:
    n = int(sr * ms / 1000.0)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"\x00\x00" * n)


def concat_wavs(parts: list[Path], out: Path) -> None:
    frames = []
    sr = None
    sw = None
    ch = None
    for p in parts:
        with wave.open(str(p), "rb") as w:
            if sr is None:
                sr, sw, ch = w.getframerate(), w.getsampwidth(), w.getnchannels()
            else:
                assert w.getframerate() == sr and w.getsampwidth() == sw
            frames.append(w.readframes(w.getnframes()))
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(ch or 1)
        w.setsampwidth(sw or 2)
        w.setframerate(sr or 48000)
        for f in frames:
            w.writeframes(f)


def resample_to_48k_mono(src: Path, dst: Path) -> None:
    """RVC output may be 40k; normalize for fair concat/compare."""
    subprocess.run(
        [
            "afconvert",
            "-f",
            "WAVE",
            "-d",
            "LEI16@48000",
            "-c",
            "1",
            str(src),
            str(dst),
        ],
        check=True,
        capture_output=True,
    )


def diagnose_rates() -> dict:
    probe = "one two three four five six seven eight nine ten"
    rows = []
    for rate in [None, 220, 200, 185, 175, 165, 160, 150, 145, 135, 125]:
        wav = OUT / "diag" / f"probe_r{rate if rate is not None else 'default'}.wav"
        gen_s = say_to_wav(probe, wav, rate=rate)
        dur = wav_duration(wav)
        rows.append(
            {
                "rate_arg": rate,
                "duration_s": round(dur, 3),
                "gen_s": round(gen_s, 3),
                "wpm_est": round(10 / (dur / 60.0), 1),
            }
        )
    return {"probe_text": probe, "voice": VOICE, "rows": rows}


def diagnose_pipeline(paragraph: str) -> dict:
    from context.speech_safe import SpeechSafeState, strip_for_speech, split_speakable_sentences

    cleaned = strip_for_speech(paragraph)
    sentences, rem = split_speakable_sentences(cleaned + " ")  # force?
    # Without trailing end, split may hold remainder
    sents, rem2 = split_speakable_sentences(cleaned)
    # Simulate scheduler: add final flush
    state = SpeechSafeState()
    state.on_text_chunk(paragraph, authorized_final=True)
    popped = state.pop_speech_sentences()
    flushed = state.flush_remaining_speech()
    return {
        "config_rate_comment": "config.toml has `# rate = 175` commented → rate=None → say default",
        "tts_rvc_voice_a": RVC_PARAMS,
        "strip_len": len(cleaned),
        "split_speakable_without_final_punct_remainder": rem2,
        "pop_speech_sentences": popped,
        "flush_remaining": flushed,
        "chunks_that_would_reach_say": popped + flushed,
        "chunk_count": len(popped) + len(flushed),
        "punctuation_kept": {
            "commas": cleaned.count(","),
            "periods": cleaned.count("."),
            "semicolons": cleaned.count(";"),
        },
        "note": (
            "Production EN RVC path currently feeds each SpeechQueue item as one say→RVC→play "
            "utterance. Clause pauses inside a chunk come only from say's interpretation of "
            "punctuation, not from explicit silence insertion."
        ),
    }


def build_variant(
    *,
    name: str,
    rate: int | None,
    clauses: list[dict] | None,
    holder,
    cfg: dict,
) -> dict:
    """Offline generation. TTFA here = time to finish first clause audio file (not live play)."""
    t_dir = OUT / name
    t_dir.mkdir(parents=True, exist_ok=True)
    meta: dict = {
        "name": name,
        "rate": rate,
        "rvc": dict(RVC_PARAMS),
        "clauses": clauses,
        "chunks": [],
    }

    if clauses is None:
        plan = [{"text": PARAGRAPH, "pause_after_ms": 0, "kind": "full", "chars": len(PARAGRAPH)}]
    else:
        plan = clauses

    say_parts: list[Path] = []
    rvc_parts: list[Path] = []
    first_clause_done_s: float | None = None
    t_all0 = time.perf_counter()

    for i, cl in enumerate(plan):
        say_wav = t_dir / f"chunk{i:02d}_say.wav"
        rvc_raw = t_dir / f"chunk{i:02d}_rvc_raw.wav"
        rvc_48 = t_dir / f"chunk{i:02d}_rvc.wav"
        gen_say = say_to_wav(cl["text"], say_wav, rate=rate)
        t_c0 = time.perf_counter()
        convert_s = holder.convert_file(cfg, inp=say_wav, out=rvc_raw)
        convert_wall = time.perf_counter() - t_c0
        resample_to_48k_mono(rvc_raw, rvc_48)
        if first_clause_done_s is None:
            first_clause_done_s = time.perf_counter() - t_all0
        chunk_meta = {
            "i": i,
            "text": cl["text"],
            "chars": len(cl["text"]),
            "pause_after_ms": int(cl.get("pause_after_ms") or 0),
            "say_gen_s": round(gen_say, 3),
            "say_duration_s": wav_info(say_wav)["duration_s"],
            "rvc_convert_s": round(convert_s, 3),
            "rvc_convert_wall_s": round(convert_wall, 3),
            "rvc_duration_s": wav_info(rvc_48)["duration_s"],
            "say_pauses": pause_distribution(say_wav),
            "rvc_pauses": pause_distribution(rvc_48),
        }
        meta["chunks"].append(chunk_meta)
        say_parts.append(say_wav)
        rvc_parts.append(rvc_48)
        pause_ms = int(cl.get("pause_after_ms") or 0)
        if pause_ms > 0 and i < len(plan) - 1:
            sil = t_dir / f"chunk{i:02d}_silence.wav"
            write_silence_wav(sil, ms=pause_ms, sr=48000)
            say_parts.append(sil)
            rvc_parts.append(sil)

    say_out = OUT / f"{name}_say.wav"
    rvc_out = OUT / f"{name}_rvc.wav"
    concat_wavs(say_parts, say_out)
    concat_wavs(rvc_parts, rvc_out)
    meta["say_out"] = str(say_out)
    meta["rvc_out"] = str(rvc_out)
    meta["say_info"] = wav_info(say_out)
    meta["rvc_info"] = wav_info(rvc_out)
    meta["say_pause_dist"] = pause_distribution(say_out)
    meta["rvc_pause_dist"] = pause_distribution(rvc_out)
    meta["offline_total_gen_s"] = round(time.perf_counter() - t_all0, 3)
    meta["offline_time_to_first_clause_audio_s"] = round(first_clause_done_s or 0.0, 3)
    meta["note_ttfa"] = (
        "offline_time_to_first_clause_audio_s is generation time until first chunk WAV exists; "
        "not Aqua playback latency."
    )
    return meta


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    from context.tts_rvc import get_rvc_holder, reset_rvc_for_tests, rvc_config

    report: dict = {
        "version_tree": "wt/prosody-104",
        "paragraph": PARAGRAPH,
        "voice": VOICE,
        "rvc_voice_a": RVC_PARAMS,
    }
    report["diagnose_rates"] = diagnose_rates()
    report["diagnose_pipeline"] = diagnose_pipeline(PARAGRAPH)

    # Pick B rate: first measured slower than default with clear duration gain
    default_wpm = next(
        r["wpm_est"] for r in report["diagnose_rates"]["rows"] if r["rate_arg"] is None
    )
    # Prefer ~160-ish actual; from probe, 160 and 145 collapsed — pick measured distinct
    candidates = [
        r for r in report["diagnose_rates"]["rows"] if r["rate_arg"] and r["wpm_est"] < default_wpm - 5
    ]
    # Prefer rate_arg 160 if present in distinct set, else slowest mild
    rate_b = 160
    if candidates:
        # choose closest to 185 wpm if available else first
        rate_b = sorted(candidates, key=lambda r: abs(r["wpm_est"] - 185))[0]["rate_arg"]

    reset_rvc_for_tests()
    holder = get_rvc_holder()
    cfg = rvc_config({"tts_rvc": {"enabled": True, **RVC_PARAMS}})
    holder.ensure(cfg)

    clauses_c = plan_clauses(PARAGRAPH)
    report["plan_c"] = clauses_c

    report["variants"] = {}
    report["variants"]["A_baseline"] = build_variant(
        name="A_baseline", rate=None, clauses=None, holder=holder, cfg=cfg
    )
    report["variants"]["B_rate"] = build_variant(
        name="B_rate", rate=int(rate_b), clauses=None, holder=holder, cfg=cfg
    )
    report["variants"]["C_rate_prosody"] = build_variant(
        name="C_rate_prosody",
        rate=int(rate_b),
        clauses=clauses_c,
        holder=holder,
        cfg=cfg,
    )

    # Summary table
    summary = []
    for key, v in report["variants"].items():
        summary.append(
            {
                "variant": key,
                "rate": v["rate"],
                "chunks": len(v["chunks"]),
                "say_duration_s": v["say_info"]["duration_s"],
                "rvc_duration_s": v["rvc_info"]["duration_s"],
                "rvc_convert_sum_s": round(sum(c["rvc_convert_s"] for c in v["chunks"]), 3),
                "offline_gen_s": v["offline_total_gen_s"],
                "offline_first_clause_s": v["offline_time_to_first_clause_audio_s"],
                "say_pause_count": v["say_pause_dist"]["pause_count"],
                "rvc_pause_count": v["rvc_pause_dist"]["pause_count"],
                "say_pause_total_ms": v["say_pause_dist"]["pause_total_ms"],
                "rvc_pause_total_ms": v["rvc_pause_dist"]["pause_total_ms"],
                "say_wav": v["say_out"],
                "rvc_wav": v["rvc_out"],
            }
        )
    report["summary"] = summary

    out_json = OUT / "REPORT.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = []
    md.append("# VEGA Prosody 104 — comparison (Voice A)\n")
    md.append("Offline experiment only. **Defaults unchanged.** No merge/deploy.\n")
    md.append(f"Voice: `{VOICE}`. RVC Voice A: `{RVC_PARAMS}`.\n")
    md.append("## Diagnosis\n")
    md.append(
        f"- Config `[tts] rate` is commented (`# rate = 175`) → production passes `rate=None` → macOS `say` default.\n"
    )
    md.append(
        f"- Probe WPM (10 words): default ≈ **{default_wpm}**; B uses `-r {rate_b}`.\n"
    )
    md.append(
        f"- Current chunking: speech-safe splits on sentence end; this paragraph reaches say as "
        f"**{report['diagnose_pipeline']['chunk_count']}** chunk(s) "
        f"(flush remaining if no terminal split).\n"
    )
    md.append(
        "- Punctuation is preserved into `say`; EN RVC does not add pauses unless present in source audio "
        "or inserted by this offline C assembler.\n"
    )
    md.append("## Variants\n")
    md.append("| Variant | rate | chunks | say_s | rvc_s | RVC convert Σs | say pauses | rvc pauses |\n")
    md.append("|---|---:|---:|---:|---:|---:|---:|---:|\n")
    for s in summary:
        md.append(
            f"| {s['variant']} | {s['rate']} | {s['chunks']} | {s['say_duration_s']} | "
            f"{s['rvc_duration_s']} | {s['rvc_convert_sum_s']} | "
            f"{s['say_pause_count']} ({s['say_pause_total_ms']}ms) | "
            f"{s['rvc_pause_count']} ({s['rvc_pause_total_ms']}ms) |\n"
        )
    md.append("\n## Files\n")
    for s in summary:
        md.append(f"- `{s['variant']}` say: `{s['say_wav']}`\n")
        md.append(f"- `{s['variant']}` rvc: `{s['rvc_wav']}`\n")
    md.append(
        "\n## TTFA note\n`offline_first_clause_s` is generation time to first chunk file, not Aqua playback latency.\n"
    )
    md.append("\n## Stop\nNo production pacing/config changes applied.\n")
    out_md = OUT / "REPORT.md"
    out_md.write_text("".join(md), encoding="utf-8")
    # also copy into repo docs (non-default)
    docs = ROOT / "voice_lab" / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "prosody_104_REPORT.json").write_text(out_json.read_text(), encoding="utf-8")
    (docs / "prosody_104_REPORT.md").write_text(out_md.read_text(), encoding="utf-8")

    print(out_md.read_text())
    print("Wrote", out_json)
    print("Wrote", out_md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
