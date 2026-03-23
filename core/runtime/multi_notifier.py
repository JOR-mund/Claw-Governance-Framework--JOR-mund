"""
core.runtime.multi_notifier
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``MultiNotifier`` fans a single notification call out to multiple
``BaseNotifier`` backends concurrently.

Usage::

    from core.runtime.multi_notifier import MultiNotifier
    from adapters.feishu.notifier import FeishuNotifier
    from adapters.slack.notifier  import SlackNotifier

    multi = MultiNotifier([
        FeishuNotifier(app_id=…, app_secret=…, destination="oc_abc"),
        SlackNotifier(token=…, destination="#alerts"),
    ])

    # Any call is forwarded to all backends; errors are collected, not raised.
    multi.send_text("", "Hello from CGF")    # destination ignored when backends carry their own
    multi.send_alert("", session_id=…, …)

Each backend can carry a **default destination** so callers don't need to
know channel-specific IDs.  Pass ``destination=""`` and the backend uses
its own default.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_EXCEPTION
from typing import Any, Dict, List, Optional

from core.runtime.notifier_base import BaseNotifier

# Number of worker threads kept alive across fan-out calls.  Sized to
# comfortably handle the typical max number of notification backends (8)
# while leaving headroom for bursts.
_POOL_SIZE = 8
_FAN_OUT_TIMEOUT = 15  # seconds per backend call before we give up


class MultiNotifier(BaseNotifier):
    """
    Broadcasts all notification calls to a list of ``BaseNotifier`` backends
    in parallel using a shared ``ThreadPoolExecutor``.  Errors in individual
    backends are caught and stored; they never propagate to the caller.

    Using a shared thread pool avoids the overhead of creating N new OS
    threads on every fan-out call — important when channels are many or
    notifications are frequent.

    Parameters
    ----------
    backends : list[BaseNotifier]
        Active notification backends.  Pass an empty list to create a
        silent no-op notifier.
    """

    channel_name = "multi"

    def __init__(self, backends: List[BaseNotifier]) -> None:
        self._backends = list(backends)
        self._errors:  List[Dict[str, Any]] = []
        self._pool = ThreadPoolExecutor(
            max_workers=_POOL_SIZE,
            thread_name_prefix="cgf-notifier",
        )

    # ------------------------------------------------------------------ #
    # Backend management                                                   #
    # ------------------------------------------------------------------ #

    def add(self, backend: BaseNotifier) -> None:
        """Add a backend at runtime."""
        self._backends.append(backend)

    def remove(self, channel_name: str) -> int:
        """Remove all backends whose ``channel_name`` matches.  Returns count removed."""
        before = len(self._backends)
        self._backends = [b for b in self._backends if b.channel_name != channel_name]
        return before - len(self._backends)

    @property
    def backends(self) -> List[BaseNotifier]:
        return list(self._backends)

    @property
    def last_errors(self) -> List[Dict[str, Any]]:
        """Return and clear the list of errors from the last fan-out."""
        errs, self._errors = self._errors, []
        return errs

    def shutdown(self, wait: bool = True) -> None:
        """Shut down the internal thread pool.  Call during application teardown."""
        self._pool.shutdown(wait=wait)

    # ------------------------------------------------------------------ #
    # Fan-out helpers                                                       #
    # ------------------------------------------------------------------ #

    def _fan_out(self, method: str, destination: str, **kwargs: Any) -> Dict[str, Any]:
        """
        Submit ``method`` for every backend to the shared thread pool and
        collect results.  Each future is given up to ``_FAN_OUT_TIMEOUT``
        seconds to complete.
        """
        results: Dict[str, Any] = {}
        errors:  List[Dict[str, Any]] = []

        future_to_name = {
            self._pool.submit(getattr(b, method), destination, **kwargs): b.channel_name
            for b in self._backends
        }

        done, not_done = wait(
            future_to_name.keys(), timeout=_FAN_OUT_TIMEOUT
        )

        for future in done:
            name = future_to_name[future]
            exc = future.exception()
            if exc is not None:
                errors.append({"channel": name, "error": str(exc)})
            else:
                results[name] = future.result()

        for future in not_done:
            name = future_to_name[future]
            errors.append({"channel": name, "error": "timed out"})
            future.cancel()

        self._errors = errors
        return results

    # ------------------------------------------------------------------ #
    # BaseNotifier interface                                                #
    # ------------------------------------------------------------------ #

    def send_text(self, destination: str, text: str, **kwargs: Any) -> Dict[str, Any]:
        return self._fan_out("send_text", destination, text=text, **kwargs)

    def send_alert(self, destination: str, **kwargs: Any) -> Dict[str, Any]:
        return self._fan_out("send_alert", destination, **kwargs)

    def send_approval(self, destination: str, **kwargs: Any) -> Dict[str, Any]:
        return self._fan_out("send_approval", destination, **kwargs)

    def send_task_result(self, destination: str, **kwargs: Any) -> Dict[str, Any]:
        return self._fan_out("send_task_result", destination, **kwargs)

    def receive_approval_reply(self, request_id: str, approved: bool) -> bool:
        """Route the reply to every backend that supports it; return True if any found it."""
        found = False
        for backend in self._backends:
            if backend.receive_approval_reply(request_id, approved):
                found = True
        return found
