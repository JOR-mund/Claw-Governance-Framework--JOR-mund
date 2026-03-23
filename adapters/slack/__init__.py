"""
adapters.slack
~~~~~~~~~~~~~~

Slack integration for CGF-CLAW.

Notifier uses the Slack Web API (chat.postMessage).
BotServer listens for Slack Events API payloads (URL verification + message events).

Quick start::

    from adapters.slack import SlackNotifier, SlackBotServer

    notifier = SlackNotifier(token="xoxb-...", destination="#cgf-alerts")
    notifier.send_text("", "Hello from CGF!")

    bot = SlackBotServer(notifier=notifier, signing_secret="...", port=8081)
    bot.start()
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from core.runtime.notifier_base import BaseNotifier
from core.runtime.bot_base import BaseBotServer

_CHAT_POST = "https://slack.com/api/chat.postMessage"


class SlackNotifier(BaseNotifier):
    """
    Parameters
    ----------
    token : str
        Bot OAuth token (``xoxb-…``).
    destination : str
        Default Slack channel or user DM ID (``#channel`` or ``U…``).
    timeout : float
        HTTP timeout in seconds.
    """

    channel_name = "slack"

    def __init__(self, token: str, destination: str = "", timeout: float = 10.0) -> None:
        self._token       = token
        self._destination = destination
        self._timeout     = timeout

    def send_text(self, destination: str, text: str, **kwargs: Any) -> Dict[str, Any]:
        dest = destination or self._destination
        data = json.dumps({"channel": dest, "text": text}).encode()
        req  = urllib.request.Request(_CHAT_POST, data=data, headers={
            "Content-Type":  "application/json; charset=utf-8",
            "Authorization": f"Bearer {self._token}",
        }, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Slack HTTP {e.code}: {e.read().decode()}") from e


class SlackBotServer(BaseBotServer):
    """
    Slack Events API webhook server.

    Parameters
    ----------
    notifier : SlackNotifier
    signing_secret : str
        Used to verify Slack request signatures (recommended).
    adapter : optional
        FeishuClawAdapter (or any adapter with ``receive_approval_reply``).
    host, port : str, int
    """

    channel_name = "slack"

    def __init__(
        self,
        notifier: SlackNotifier,
        signing_secret: str = "",
        adapter: Any = None,
        host: str = "0.0.0.0",
        port: int = 8081,
    ) -> None:
        super().__init__(notifier, verification_token=signing_secret, host=host, port=port)
        self._signing_secret = signing_secret
        self._adapter = adapter

    # ── Request signature verification ──

    def _verify_raw_request(self, raw: bytes, headers: dict) -> bool:
        """Verify Slack's X-Slack-Signature before parsing the body."""
        if not self._signing_secret:
            return True
        timestamp = headers.get("X-Slack-Request-Timestamp", "")
        signature = headers.get("X-Slack-Signature", "")
        if not timestamp or not signature:
            return False
        # Reject replayed requests older than 5 minutes
        try:
            if abs(time.time() - float(timestamp)) > 300:
                return False
        except ValueError:
            return False
        return self._verify_signature(timestamp, raw, signature)

    # ── URL verification (Slack sends a url_verification event) ──

    def _extract_challenge(self, body: Dict[str, Any]) -> Optional[str]:
        if body.get("type") == "url_verification":
            return body.get("challenge", "")
        return None

    # ── Signature verification ──

    def _verify_signature(self, timestamp: str, raw_body: bytes, signature: str) -> bool:
        if not self._signing_secret:
            return True
        base    = f"v0:{timestamp}:".encode() + raw_body
        expected = "v0=" + hmac.new(
            self._signing_secret.encode(), base, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    # ── Parse Slack event_callback ──

    def _parse_event(self, body: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
        if body.get("type") != "event_callback":
            return None
        event = body.get("event", {})
        if event.get("type") != "message" or event.get("subtype"):
            return None  # skip bot messages, edits, etc.
        user_id = event.get("user", "")
        channel = event.get("channel", "")
        text    = event.get("text", "").strip()
        if not user_id or not text:
            return None
        return user_id, channel, text

    # ── Reply ──

    def _reply(self, chat_id: str, text: str) -> None:
        try:
            self._notifier.send_text(chat_id, text)
        except Exception:
            pass


__all__ = ["SlackNotifier", "SlackBotServer"]
