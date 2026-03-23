"""
core.runtime.notifier_base
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Abstract base class for all CGF notification backends.

Every channel (Feishu, Slack, Telegram, DingTalk, Webhook …) subclasses
``BaseNotifier`` and implements the three core methods:

* ``send_text``       — plain message to a channel / chat / topic
* ``send_alert``      — pre-formatted heartbeat stale-session alert
* ``send_approval``   — pre-formatted action approval request
* ``send_task_result``— pre-formatted task completion summary

``MultiNotifier`` fans a single call out to N backends in parallel so that
callers never need to know how many channels are active.

Extending
---------
Minimum viable implementation::

    from core.runtime.notifier_base import BaseNotifier

    class MyNotifier(BaseNotifier):
        channel_name = "myservice"

        def send_text(self, destination: str, text: str, **kwargs) -> dict:
            # post to your service, return whatever the API gives back
            ...

``destination`` semantics are channel-specific (chat_id, webhook URL,
channel name, phone number, …) but always a plain string so that
``runtime.json`` can carry it without special types.
"""
from __future__ import annotations

import abc
from datetime import datetime, timezone
from typing import Any, Dict, Optional


class BaseNotifier(abc.ABC):
    """
    Transport-agnostic notification interface.

    Subclasses must implement ``send_text``; the other methods have
    default implementations that delegate to ``send_text`` with a
    formatted string, so minimal adapters only need one method.
    """

    #: Human-readable identifier used in logs and ``runtime.json``.
    channel_name: str = "base"

    # ------------------------------------------------------------------ #
    # Core — subclasses MUST implement                                     #
    # ------------------------------------------------------------------ #

    @abc.abstractmethod
    def send_text(self, destination: str, text: str, **kwargs: Any) -> Dict[str, Any]:
        """
        Send *text* to *destination*.

        Parameters
        ----------
        destination : str
            Channel-specific address (chat_id, webhook URL, @handle, …).
        text : str
            Plain-text message body.

        Returns
        -------
        dict
            Whatever the underlying API returns; ``{}`` on channels that
            have no response body (e.g. outgoing webhooks).
        """

    # ------------------------------------------------------------------ #
    # Higher-level — default implementations delegate to send_text        #
    # ------------------------------------------------------------------ #

    def send_alert(
        self,
        destination: str,
        session_id: str,
        reason: str,
        age_seconds: float,
        timeout_seconds: float,
        profile: str = "",
        namespace: str = "",
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Send a heartbeat stale-session alert."""
        now  = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        over = round(age_seconds - timeout_seconds, 1)
        lines = [
            "⚠️  CGF 心跳告警",
            "",
            f"会话 ID  : {session_id}",
            f"状态     : {reason.upper()}（已超时 {over} s）",
            f"最后活跃 : {age_seconds:.1f} s 前（阈值 {timeout_seconds} s）",
        ]
        if profile:
            lines.append(f"Profile  : {profile}")
        if namespace:
            lines.append(f"命名空间 : {namespace}")
        lines += ["", f"时间     : {now}"]
        return self.send_text(destination, "\n".join(lines), **kwargs)

    def send_approval(
        self,
        destination: str,
        request_id: str,
        capability: str,
        action: str,
        risk: str,
        timeout_seconds: float = 120,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Send an approval request prompt."""
        lines = [
            "🔐 CGF 审批请求",
            "",
            f"能力     : {capability}",
            f"操作     : {action}",
            f"风险等级 : {risk}",
            f"请求 ID  : {request_id}",
            "",
            f"批准: /approve {request_id}",
            f"拒绝: /deny {request_id}",
            f"（{int(timeout_seconds)} 秒内无响应将回退到本地提示）",
        ]
        return self.send_text(destination, "\n".join(lines), **kwargs)

    def send_task_result(
        self,
        destination: str,
        status: str,
        goal: str,
        request_id: str,
        warning: Optional[str] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Send a task completion / failure summary."""
        icon  = {"success": "✅", "blocked": "🚫", "degraded": "⚠️"}.get(status, "ℹ️")
        lines = [
            f"{icon} 任务结束 [{status.upper()}]",
            "",
            f"目标    : {goal}",
            f"请求 ID : {request_id}",
        ]
        if warning:
            lines.append(f"警告    : {warning}")
        return self.send_text(destination, "\n".join(lines), **kwargs)

    # ------------------------------------------------------------------ #
    # Optional — approval reply routing (two-way channels override this)  #
    # ------------------------------------------------------------------ #

    def receive_approval_reply(self, request_id: str, approved: bool) -> bool:
        """
        Called by a bot server when it receives an /approve or /deny command.

        Returns True if the request was found and the event was set.
        Default: no-op (one-way channels cannot receive replies).
        """
        return False
