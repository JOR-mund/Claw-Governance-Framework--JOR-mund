"""
core.runtime.bot_base
~~~~~~~~~~~~~~~~~~~~~~

Abstract base class for two-way bot servers (Feishu, Slack, Telegram, …).

Each channel subclass only needs to implement:

* ``_parse_event(body)``  → ``(user_id, chat_id, text)`` or ``None``
* ``_reply(chat_id, text)``

The base class handles:

* HTTP server lifecycle (start / stop / context-manager)
* Per-user ``WizardSession`` management
* ``/setup``, ``/cancel``, ``/status``, ``/approve``, ``/deny`` commands
"""
from __future__ import annotations

import abc
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional, Tuple, TYPE_CHECKING

from core.runtime.wizard import WizardSession

if TYPE_CHECKING:
    from core.runtime.notifier_base import BaseNotifier


class BaseBotServer(abc.ABC):
    """
    HTTP-based bot server skeleton.

    Parameters
    ----------
    notifier : BaseNotifier
        Used to send outgoing messages.
    verification_token : str, optional
        If provided, incoming requests are validated against this token.
    host : str
        Bind address (default ``"0.0.0.0"``).
    port : int
        Listen port.
    """

    #: Override in subclasses; shown in repr.
    channel_name: str = "base"

    def __init__(
        self,
        notifier: "BaseNotifier",
        verification_token: str = "",
        host: str = "0.0.0.0",
        port: int = 8080,
    ) -> None:
        self._notifier  = notifier
        self._token     = verification_token
        self._host      = host
        self._port      = port
        self._sessions: Dict[str, WizardSession] = {}
        # Lock protecting _sessions: each incoming request is dispatched in its
        # own daemon thread, so concurrent reads/writes to the dict must be
        # serialised to avoid RuntimeError / state corruption.
        self._sessions_lock = threading.Lock()
        self._httpd: Optional[HTTPServer] = None
        self._thread:  Optional[threading.Thread] = None

        # FeishuClawAdapter (or equivalent) for approval routing
        self._adapter: Any = None

    # ------------------------------------------------------------------ #
    # Abstract: channels implement these two methods                       #
    # ------------------------------------------------------------------ #

    @abc.abstractmethod
    def _parse_event(
        self, body: Dict[str, Any]
    ) -> Optional[Tuple[str, str, str]]:
        """
        Parse a raw event body into ``(user_id, chat_id, text)``.

        Return ``None`` to ignore the event (wrong type, wrong bot, etc.).
        """

    @abc.abstractmethod
    def _reply(self, chat_id: str, text: str) -> None:
        """Send *text* back to *chat_id*."""

    # ------------------------------------------------------------------ #
    # Lifecycle                                                             #
    # ------------------------------------------------------------------ #

    def start(self) -> "BaseBotServer":
        if self._thread and self._thread.is_alive():
            return self
        handler = _make_handler(self)
        self._httpd = HTTPServer((self._host, self._port), handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name=f"cgf-bot-{self.channel_name}",
            daemon=True,
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def address(self) -> str:
        return f"http://{self._host}:{self._port}"

    def __enter__(self) -> "BaseBotServer":
        return self.start()

    def __exit__(self, *_: Any) -> None:
        self.stop()

    def __repr__(self) -> str:
        state = "running" if self.running else "stopped"
        return f"<{self.__class__.__name__} {self.address} [{state}]>"

    # ------------------------------------------------------------------ #
    # Event dispatch (shared logic for all channels)                       #
    # ------------------------------------------------------------------ #

    def handle_raw(self, body: Dict[str, Any]) -> Optional[str]:
        """
        Top-level entry point called by the HTTP handler.

        Returns the challenge string for URL-verification requests,
        or None otherwise (reply is sent asynchronously).
        """
        challenge = self._extract_challenge(body)
        if challenge is not None:
            return challenge

        parsed = self._parse_event(body)
        if parsed is None:
            return None

        user_id, chat_id, text = parsed

        def _handle() -> None:
            reply = self._dispatch(user_id, text)
            if reply:
                self._reply(chat_id, reply)

        threading.Thread(target=_handle, daemon=True).start()
        return None

    def _extract_challenge(self, body: Dict[str, Any]) -> Optional[str]:
        """Override to handle channel-specific URL verification."""
        return None

    def _verify_raw_request(self, raw: bytes, headers: Dict[str, str]) -> bool:
        """
        Override to verify request authenticity before JSON parsing.
        Default: always allow.
        """
        return True

    def _dispatch(self, user_id: str, text: str) -> str:
        text = text.strip()
        cmd  = text.split()[0].lower() if text else ""

        if cmd == "/setup":
            sess = WizardSession(user_id)
            with self._sessions_lock:
                self._sessions[user_id] = sess
            return sess.first_prompt()

        if cmd == "/cancel":
            with self._sessions_lock:
                self._sessions.pop(user_id, None)
            return "✅ 向导已取消。"

        if cmd == "/status":
            return f"ℹ️  CGF bot [{self.channel_name}] 运行中。/setup 启动配置向导。"

        if cmd == "/approve":
            parts = text.split()
            req_id = parts[1] if len(parts) > 1 else ""
            if self._adapter and req_id:
                found = self._adapter.receive_approval_reply(req_id, approved=True)
                return f"✅ 已批准请求 {req_id}。" if found else f"⚠️ 未找到请求 {req_id}。"
            return "⚠️ 未配置 adapter 或缺少请求 ID。"

        if cmd == "/deny":
            parts = text.split()
            req_id = parts[1] if len(parts) > 1 else ""
            if self._adapter and req_id:
                found = self._adapter.receive_approval_reply(req_id, approved=False)
                return f"🚫 已拒绝请求 {req_id}。" if found else f"⚠️ 未找到请求 {req_id}。"
            return "⚠️ 未配置 adapter 或缺少请求 ID。"

        # wizard answer
        with self._sessions_lock:
            sess = self._sessions.get(user_id)

        if sess:
            reply = sess.process_answer(text)
            if sess.done:
                with self._sessions_lock:
                    self._sessions.pop(user_id, None)
            return reply

        return "发送 /setup 开始配置向导，/approve <id> 或 /deny <id> 审批操作。"


# ── Generic HTTP handler factory ─────────────────────────────────────────────

def _make_handler(bot: BaseBotServer):
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            self._ok({"status": "ok", "channel": bot.channel_name})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", 0))
            raw    = self.rfile.read(length)

            if not bot._verify_raw_request(raw, dict(self.headers)):
                self._ok({"error": "unauthorized"}, 401)
                return

            try:
                body = json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._ok({"error": "bad json"}, 400)
                return

            challenge = bot.handle_raw(body)
            if challenge is not None:
                self._ok({"challenge": challenge})
            else:
                self._ok({"code": 0})

        def _ok(self, data: Dict[str, Any], code: int = 200) -> None:
            payload = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return _Handler
