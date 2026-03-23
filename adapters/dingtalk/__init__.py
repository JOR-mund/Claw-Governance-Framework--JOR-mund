"""
adapters.dingtalk
~~~~~~~~~~~~~~~~~

DingTalk (钉钉) custom robot webhook notifier for CGF-CLAW.

DingTalk custom robots are one-way: they only POST to a webhook URL.
There is no interactive bot server for DingTalk via this interface
(interactive robots require enterprise DingTalk app credentials and a
more complex API — use the ``FeishuClawAdapter`` pattern if you need
two-way interaction).

Quick start::

    from adapters.dingtalk import DingTalkNotifier

    notifier = DingTalkNotifier(
        webhook="https://oapi.dingtalk.com/robot/send?access_token=xxx",
        secret="SEC…",   # optional signing secret
    )
    notifier.send_text("", "CGF 心跳告警")
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
import base64
from typing import Any, Dict

from core.runtime.notifier_base import BaseNotifier


class DingTalkNotifier(BaseNotifier):
    """
    Parameters
    ----------
    webhook : str
        Full DingTalk robot webhook URL (includes access_token).
    secret : str, optional
        Signing secret for timestamp-based request validation.
    destination : str
        Ignored (DingTalk webhooks target a single group); kept for
        interface compatibility.
    timeout : float
    """

    channel_name = "dingtalk"

    def __init__(
        self,
        webhook: str,
        secret: str = "",
        destination: str = "",
        timeout: float = 10.0,
    ) -> None:
        self._webhook  = webhook
        self._secret   = secret
        self._timeout  = timeout

    def _sign_url(self) -> str:
        if not self._secret:
            return self._webhook
        ts   = str(round(time.time() * 1000))
        raw  = f"{ts}\n{self._secret}".encode("utf-8")
        sig  = base64.b64encode(
            hmac.new(self._secret.encode("utf-8"), raw, digestmod=hashlib.sha256).digest()
        ).decode()
        import urllib.parse
        return f"{self._webhook}&timestamp={ts}&sign={urllib.parse.quote_plus(sig)}"

    def send_text(self, destination: str, text: str, **kwargs: Any) -> Dict[str, Any]:
        url  = self._sign_url()
        data = json.dumps({"msgtype": "text", "text": {"content": text}}).encode("utf-8")
        req  = urllib.request.Request(url, data=data,
                headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"DingTalk HTTP {e.code}: {e.read().decode()}") from e


__all__ = ["DingTalkNotifier"]
