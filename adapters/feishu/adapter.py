"""
adapters.feishu.adapter
~~~~~~~~~~~~~~~~~~~~~~~~

Feishu (Lark) adapter for CGF-CLAW.

Extends ``BaseClawAdapter`` with:

* Heartbeat stale-session alerts pushed to a Feishu chat via
  ``FeishuNotifier``.
* Task completion notifications (success / blocked / degraded).
* ``request_approval`` routing: approval requests are sent as Feishu
  messages and the adapter waits for an ``/approve`` or ``/deny`` reply
  from the bot webhook (or falls back to console input when the bot
  server is not running).

Usage::

    from adapters.feishu.adapter import FeishuClawAdapter
    from adapters.feishu.notifier import FeishuNotifier
    from simple_agent import SimpleAgent

    notifier = FeishuNotifier(app_id="cli_xxx", app_secret="yyy")
    adapter  = FeishuClawAdapter(notifier=notifier, alert_chat_id="oc_abc")

    agent = SimpleAgent(
        profile_dir="profiles/my-agent",
        adapter=adapter,
    )

    # Attach heartbeat alerts
    adapter.attach_heartbeat_alerts(agent.heartbeat, agent.namespace)
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from adapters.base.adapter import BaseClawAdapter

if TYPE_CHECKING:
    from adapters.feishu.notifier import FeishuNotifier


class FeishuClawAdapter(BaseClawAdapter):
    """
    CGF adapter that integrates with Feishu for alerts and approvals.

    Parameters
    ----------
    notifier : FeishuNotifier
        Configured notifier instance (holds app credentials).
    alert_chat_id : str
        Chat ID to receive heartbeat alerts and task notifications.
    approval_timeout : float
        Seconds to wait for an approval reply before falling back to
        console input (default 120).
    notify_on_complete : bool
        When True, send a task-result message after every ``run()``
        call (default False — set True for background/ops agents).
    """

    host_name = "feishu"

    def __init__(
        self,
        notifier: "FeishuNotifier",
        alert_chat_id: str,
        approval_timeout: float = 120.0,
        notify_on_complete: bool = False,
    ) -> None:
        self._notifier          = notifier
        self._alert_chat_id     = alert_chat_id
        self._approval_timeout  = approval_timeout
        self._notify_on_complete = notify_on_complete

        # approval reply queue: request_id → "approved" | "denied"
        self._approval_results: Dict[str, str] = {}
        self._approval_events:  Dict[str, threading.Event] = {}
        self._approval_lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # Capability negotiation                                               #
    # ------------------------------------------------------------------ #

    def read_runtime_capabilities(self) -> List[str]:
        return ["read", "write", "execute", "communicate"]

    def negotiate_capabilities(self, requested: Dict[str, Any] | None = None) -> Dict[str, Any]:
        base = super().negotiate_capabilities(requested)
        base["supports"].update({
            "approval": True,
            "sandbox":  False,
            "workflow": False,
        })
        return base

    def map_policy_to_host(self, decision: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "feishu.approval_level": decision.get("approval_level", "none"),
            "feishu.risk":           decision.get("risk", "low"),
        }

    # ------------------------------------------------------------------ #
    # Approval via Feishu message                                          #
    # ------------------------------------------------------------------ #

    def request_approval(self, decision: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send an approval request to the Feishu alert chat and block until
        the bot receives an ``/approve <id>`` or ``/deny <id>`` command,
        or the timeout elapses (falls back to console prompt).
        """
        level = decision.get("approval_level", "none")
        if level == "none":
            return {"required_level": level, "status": "approved"}

        import uuid
        request_id = str(uuid.uuid4())[:8]

        # Register an event to wait on
        event = threading.Event()
        with self._approval_lock:
            self._approval_events[request_id]  = event
            self._approval_results[request_id] = "pending"

        # Send the approval request message to Feishu
        cap    = decision.get("capability", "?")
        action = decision.get("action", "?")
        risk   = decision.get("risk", "?")
        msg = (
            f"🔐 CGF 审批请求\n\n"
            f"能力    : {cap}\n"
            f"操作    : {action}\n"
            f"风险等级: {risk}\n"
            f"请求 ID : {request_id}\n\n"
            f"回复  /approve {request_id}  批准\n"
            f"回复  /deny {request_id}     拒绝\n"
            f"（{int(self._approval_timeout)} 秒内无响应将回退到本地提示）"
        )
        try:
            self._notifier.send_text(self._alert_chat_id, msg)
        except Exception:
            pass  # if send fails, fall through to console

        # Wait for bot to call receive_approval_reply()
        got_reply = event.wait(timeout=self._approval_timeout)

        with self._approval_lock:
            result = self._approval_results.pop(request_id, "pending")
            self._approval_events.pop(request_id, None)

        if not got_reply or result == "pending":
            # Fallback: console input
            try:
                answer = input(
                    f"[飞书超时] 本地审批 '{cap}/{action}'? [y/N]: "
                ).strip().lower()
                result = "approved" if answer in ("y", "yes") else "denied"
            except (EOFError, OSError):
                result = "denied"

        status = "approved" if result == "approved" else "denied"
        return {"required_level": level, "status": status}

    def receive_approval_reply(self, request_id: str, approved: bool) -> bool:
        """
        Called by the bot server when it receives an ``/approve`` or
        ``/deny`` command.  Returns True if the request_id was found.
        """
        with self._approval_lock:
            if request_id not in self._approval_events:
                return False
            self._approval_results[request_id] = "approved" if approved else "denied"
            self._approval_events[request_id].set()
            return True

    # ------------------------------------------------------------------ #
    # Heartbeat alert wiring                                               #
    # ------------------------------------------------------------------ #

    def attach_heartbeat_alerts(
        self,
        monitor: Any,
        namespace: str = "",
        profile: str = "",
    ) -> None:
        """
        Register a stale callback on *monitor* so every evicted session
        triggers a Feishu alert message.

        Call this once after creating ``SimpleAgent``::

            adapter.attach_heartbeat_alerts(agent.heartbeat, agent.namespace)
        """
        notifier      = self._notifier
        chat_id       = self._alert_chat_id
        timeout_secs  = getattr(monitor, "timeout_seconds", 300)

        def _on_stale(session_id: str, snap: Dict[str, Any]) -> None:
            try:
                notifier.send_alert(
                    destination  = chat_id,
                    session_id   = session_id,
                    reason       = "stale",
                    age_seconds  = snap.get("age_seconds", timeout_secs),
                    timeout_seconds = timeout_secs,
                    profile      = profile,
                    namespace    = namespace,
                )
            except Exception:
                pass  # never let an alert crash the eviction loop

        monitor.add_stale_callback(_on_stale)

    # ------------------------------------------------------------------ #
    # Optional task completion notification                                #
    # ------------------------------------------------------------------ #

    def emit_final_response(self, response: Dict[str, Any]) -> Dict[str, Any]:
        if self._notify_on_complete:
            try:
                self._notifier.send_task_result(
                    destination = self._alert_chat_id,
                    status      = response.get("status", "?"),
                    goal        = response.get("goal", ""),
                    request_id  = response.get("request_id", ""),
                    warning     = response.get("warning"),
                )
            except Exception:
                pass
        return response
