"""
adapters.telegram
~~~~~~~~~~~~~~~~~

Telegram integration for CGF-CLAW.

Notifier uses the Bot API ``sendMessage`` method.
BotServer listens for Telegram webhook updates.

Quick start::

    from adapters.telegram import TelegramNotifier, TelegramBotServer

    notifier = TelegramBotServer(token="123:ABC", destination="@mychat")
    bot = TelegramBotServer(notifier=notifier, port=8082)
    bot.start()
    # Set webhook: https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://yourserver:8082/
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from core.runtime.notifier_base import BaseNotifier
from core.runtime.bot_base import BaseBotServer

_API = "https://api.telegram.org/bot{token}/{method}"


class TelegramNotifier(BaseNotifier):
    """
    Parameters
    ----------
    token : str
        Bot token from @BotFather (``123456:ABC-DEF…``).
    destination : str | int
        Default chat_id (int) or @channel_name.
    timeout : float
    """

    channel_name = "telegram"

    def __init__(self, token: str, destination: str = "", timeout: float = 10.0) -> None:
        self._token       = token
        self._destination = str(destination)
        self._timeout     = timeout

    def _call(self, method: str, payload: Dict) -> Dict:
        url  = _API.format(token=self._token, method=method)
        data = json.dumps(payload).encode()
        req  = urllib.request.Request(url, data=data,
                headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Telegram HTTP {e.code}: {e.read().decode()}") from e

    def send_text(self, destination: str, text: str, **kwargs: Any) -> Dict[str, Any]:
        dest = destination or self._destination
        return self._call("sendMessage", {"chat_id": dest, "text": text})


class TelegramBotServer(BaseBotServer):
    """
    Telegram webhook server.

    Telegram delivers updates as POST to your webhook URL with JSON bodies
    containing an ``update`` object.
    """

    channel_name = "telegram"

    def __init__(
        self,
        notifier: TelegramNotifier,
        adapter: Any = None,
        host: str = "0.0.0.0",
        port: int = 8082,
    ) -> None:
        super().__init__(notifier, host=host, port=port)
        self._adapter = adapter

    def _parse_event(self, body: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
        msg = body.get("message") or body.get("channel_post")
        if not msg:
            return None
        text    = msg.get("text", "").strip()
        chat_id = str(msg.get("chat", {}).get("id", ""))
        user_id = str(msg.get("from", {}).get("id", chat_id))
        if not text or not chat_id:
            return None
        return user_id, chat_id, text

    def _reply(self, chat_id: str, text: str) -> None:
        try:
            self._notifier.send_text(chat_id, text)
        except Exception:
            pass


__all__ = ["TelegramNotifier", "TelegramBotServer"]
