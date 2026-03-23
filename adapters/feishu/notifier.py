"""
adapters.feishu.notifier
~~~~~~~~~~~~~~~~~~~~~~~~

Feishu (Lark) implementation of ``BaseNotifier``.

Requires only the Python standard library (urllib + json).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict

from core.runtime.notifier_base import BaseNotifier

_TOKEN_EP = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
_MSG_EP   = "https://open.feishu.cn/open-apis/im/v1/messages"


class FeishuNotifier(BaseNotifier):
    """
    Parameters
    ----------
    app_id, app_secret : str
        Feishu application credentials.
    destination : str
        Default chat_id (used when callers pass ``destination=""``).
    receive_id_type : str
        ``"chat_id"`` (default) or ``"open_id"`` / ``"user_id"``.
    timeout : float
        HTTP request timeout in seconds.
    """

    channel_name = "feishu"

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        destination: str = "",
        receive_id_type: str = "chat_id",
        timeout: float = 10.0,
    ) -> None:
        self._app_id   = app_id
        self._app_secret = app_secret
        self._destination    = destination
        self._rid_type = receive_id_type
        self._timeout  = timeout
        self._token:   str | None = None
        self._expires: float = 0.0
        self._lock = threading.Lock()

    # ── token ──

    def _get_token(self) -> str:
        # Fast path: check under lock without doing I/O.
        with self._lock:
            if self._token and time.time() < self._expires - 60:
                return self._token  # type: ignore[return-value]

        # Slow path: fetch a new token *outside* the lock so concurrent senders
        # are not blocked during the network round-trip.  Two threads may both
        # reach here and refresh simultaneously — that is harmless (idempotent)
        # and far better than serialising all senders on network latency.
        data = json.dumps({"app_id": self._app_id, "app_secret": self._app_secret}).encode()
        req  = urllib.request.Request(_TOKEN_EP, data=data,
                headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=self._timeout) as r:
            body = json.loads(r.read())

        if body.get("code") != 0:
            raise RuntimeError(f"Feishu token error: {body.get('msg')}")
        token = body.get("tenant_access_token")
        if not token:
            raise RuntimeError(
                "Feishu token response missing 'tenant_access_token'. "
                f"Response keys: {list(body.keys())}"
            )
        expires = time.time() + body.get("expire", 7200)

        # Store the refreshed token under lock.
        with self._lock:
            self._token   = token
            self._expires = expires
        return token

    # ── core ──

    def _post(self, url: str, payload: Dict) -> Dict:
        data = json.dumps(payload).encode()
        req  = urllib.request.Request(url, data=data, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._get_token()}",
        }, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Feishu HTTP {e.code}: {e.read().decode()}") from e

    # ── BaseNotifier ──

    def send_text(self, destination: str, text: str, **kwargs: Any) -> Dict[str, Any]:
        dest = destination or self._destination
        url  = f"{_MSG_EP}?receive_id_type={self._rid_type}"
        return self._post(url, {
            "receive_id": dest,
            "msg_type":   "text",
            "content":    json.dumps({"text": text}),
        })
