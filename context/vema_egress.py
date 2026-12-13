"""Fail-closed VEMA egress guard for tests and unsafe environments.

Routine automated tests must never hit production Maestro `/vema/v1/work`
(or other live gateway paths) just because a loopback tunnel is up.

Opt-in for intentional live calls (operator-controlled)::

    VEGA_ALLOW_LIVE_VEMA=1

Opt-in for unit tests that exercise HttpMaestroClient with *mocked* urllib
(still never talk to a real gateway unless the mock is wrong)::

    Same env, or ``with allow_vema_http_client_path(): ...``

Detection of test mode is multi-signal (pytest, unittest, VEGA_TEST_MODE).
"""

from __future__ import annotations

import os
import sys
import threading
import traceback
from contextlib import contextmanager
from typing import Iterator

_tls = threading.local()


class VemaEgressBlocked(RuntimeError):
    """Raised when a live VEMA HTTP call is attempted while egress is forbidden."""


def _env_truthy(name: str) -> bool:
    return (os.environ.get(name) or "").strip().casefold() in {
        "1",
        "true",
        "yes",
        "on",
    }


def in_automated_test() -> bool:
    """True when running under pytest, unittest discovery, or explicit test mode."""
    if _env_truthy("VEGA_TEST_MODE") or _env_truthy("VEGA_UNDER_TEST"):
        return True
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    # Stack frames mentioning pytest / unittest runners.
    try:
        stack = "".join(traceback.format_stack(limit=48)).casefold()
        if (
            "pytest" in stack
            or "/unittest/" in stack
            or "unittest.case" in stack
            or "unittest.main" in stack
        ):
            return True
    except Exception:  # noqa: BLE001
        pass
    # unittest loaded as __main__ runner
    main = sys.modules.get("__main__")
    if main is not None and getattr(main, "__file__", ""):
        path = str(getattr(main, "__file__", "")).casefold()
        if "test_" in path or path.endswith("unittest"):
            # Weak signal; only when VEGA_TEST_MODE unset — prefer env.
            if "tests/" in path or path.endswith("_test.py"):
                return True
    return False


def live_vema_allowed() -> bool:
    """Whether HttpMaestroClient may open a real (or test-mocked) HTTP socket."""
    if getattr(_tls, "force_allow", False):
        return True
    if _env_truthy("VEGA_ALLOW_LIVE_VEMA"):
        return True
    # Outside automated tests, live is allowed when config chooses http.
    if not in_automated_test():
        return True
    return False


def assert_live_vema_allowed(*, path: str = "", source: str = "") -> None:
    """Fail closed before any live VEMA HTTP transmission in test mode."""
    if live_vema_allowed():
        return
    detail = f"path={path or '/vema/...'} source={source or 'HttpMaestroClient'}"
    raise VemaEgressBlocked(
        "VEMA live egress blocked in test mode "
        f"({detail}). Set VEGA_ALLOW_LIVE_VEMA=1 only for explicit live tests, "
        "or use stub/mocked VEMA. Automated tests must not create Maestro threads."
    )


@contextmanager
def allow_vema_http_client_path() -> Iterator[None]:
    """Permit HttpMaestroClient code paths that mock urllib (unit tests only)."""
    prev = getattr(_tls, "force_allow", False)
    _tls.force_allow = True
    try:
        yield
    finally:
        _tls.force_allow = prev


def force_stub_transport_in_tests() -> bool:
    """Factory should prefer stub when tests run without live opt-in."""
    return in_automated_test() and not live_vema_allowed()
