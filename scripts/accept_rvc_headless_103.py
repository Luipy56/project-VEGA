#!/usr/bin/env python3
"""Headless acceptance for 0.0.103 RVC wiring (no Aqua window)."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))

os.environ["VEGA_TTS"] = "1"
os.environ["VEGA_TTS_RVC"] = "1"

from context.tts_local import LocalTTSBackend, detect_speech_language
from context.tts_rvc import (
    get_rvc_holder,
    make_tts_backend,
    reset_rvc_for_tests,
    rvc_config,
    rvc_enabled,
)

report: dict = {"version": "0.0.103", "cwd": str(ROOT), "checks": {}}

cfg = {"tts": {"enabled": True}, "tts_rvc": {"enabled": False}}  # env overrides
report["rvc_enabled_env"] = rvc_enabled(cfg)
report["rvc_cfg"] = {
    k: rvc_config(cfg)[k]
    for k in (
        "index_rate",
        "protect",
        "filter_radius",
        "pitch",
        "voice_en_source",
        "fp16",
    )
}

assert report["rvc_cfg"]["index_rate"] == 0.5
assert report["rvc_cfg"]["protect"] == 0.5
assert report["rvc_cfg"]["filter_radius"] == 3
report["checks"]["voice_a_baseline"] = "PASS"

report["lang_detect"] = {
    "hola": detect_speech_language("Hola. Sistemas nominales."),
    "explica": detect_speech_language("Explica qué es un túnel SSH."),
    "en": detect_speech_language("VEGA online. Systems nominal."),
}
report["checks"]["lang_detect"] = (
    "PASS"
    if report["lang_detect"]["hola"] == "es"
    and report["lang_detect"]["explica"] == "es"
    and report["lang_detect"]["en"] == "en"
    else "FAIL"
)

be = make_tts_backend(
    prompt_config=cfg,
    voice="Daniel",
    rate=None,
    voice_en="Daniel",
    voice_es="Mónica",
)
report["backend"] = getattr(be, "name", type(be).__name__)
assert be.name == "doom_vega_rvc"
report["checks"]["factory_rvc"] = "PASS"

t0 = time.perf_counter()
ok_en = be.speak("VEGA online. Systems nominal.")
en_s = time.perf_counter() - t0
report["en"] = {
    "ok": ok_en,
    "path": be.last_path,
    "error": be.last_error,
    "wall_s": round(en_s, 3),
    "convert_s": get_rvc_holder().last_convert_s,
    "load_s": get_rvc_holder().last_load_s,
}
report["checks"]["english_rvc"] = (
    "PASS" if ok_en and be.last_path == "rvc_en" else "FAIL"
)

ok_hola = be.speak("Hola. Sistemas nominales.")
path_hola = be.last_path
ok_expl = be.speak("Explica qué es un túnel SSH.")
path_expl = be.last_path
report["es"] = {
    "hola_ok": ok_hola,
    "hola_path": path_hola,
    "explica_ok": ok_expl,
    "explica_path": path_expl,
}
report["checks"]["spanish_native"] = (
    "PASS"
    if ok_hola and ok_expl and path_hola == "say_es" and path_expl == "say_es"
    else "FAIL"
)

cancel = threading.Event()


def arm() -> None:
    time.sleep(0.05)
    cancel.set()


threading.Thread(target=arm, daemon=True).start()
t1 = time.perf_counter()
ok_c = be.speak(
    "Mission update. Local inference is active and under review.",
    cancel_event=cancel,
)
report["cancel"] = {
    "ok_returned": ok_c,
    "wall_s": round(time.perf_counter() - t1, 3),
    "path": be.last_path,
}
report["checks"]["cancel"] = "PASS" if ok_c is False else "WARN"

os.environ["VEGA_TTS_RVC"] = "0"
reset_rvc_for_tests()
be2 = make_tts_backend(
    prompt_config={"tts_rvc": {"enabled": True}},
    voice="Samantha",
    rate=None,
    voice_en="Samantha",
    voice_es="Mónica",
)
report["disabled_backend"] = be2.name
report["checks"]["disable_restores_say"] = (
    "PASS" if isinstance(be2, LocalTTSBackend) else "FAIL"
)
ok_say = be2.speak("Native say restored.")
report["disabled_speak"] = ok_say
report["checks"]["disabled_speak"] = "PASS" if ok_say else "FAIL"

fails = [k for k, v in report["checks"].items() if v == "FAIL"]
report["result"] = "FAIL" if fails else "PASS"
print(json.dumps(report, indent=2))
raise SystemExit(1 if fails else 0)
