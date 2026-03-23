"""
adapters.feishu.bot
~~~~~~~~~~~~~~~~~~~~

Feishu-specific bot server — extends ``BaseBotServer``.

Only implements ``_parse_event`` (Feishu event schema) and ``_reply``
(send via FeishuNotifier).  All wizard / command logic lives in the base.

Security note — verification_token vs encrypt_key
--------------------------------------------------
Feishu supports two levels of inbound-request verification:

1. **Plain token** (``verification_token``): the token string is sent in
   plain-text inside the JSON body.  Easy to set up but vulnerable to
   replay / token-sniffing in transit if TLS is absent.

2. **AES encryption** (``encrypt_key``): the entire payload is AES-CBC
   encrypted by Feishu using a key derived from your ``encrypt_key`` via
   SHA-256.  This is Feishu's *recommended* production mode (飞书文档:
   "开放平台事件订阅 > 加密传输").  When ``encrypt_key`` is supplied,
   this class decrypts the payload before processing it, providing strong
   tamper-evidence even over plain HTTP.

For production deployments, always supply ``encrypt_key``.
``verification_token``-only mode is accepted for local development but
will emit a ``RuntimeWarning`` at startup.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import warnings
from typing import Any, Dict, Optional, Tuple, TYPE_CHECKING

from core.runtime.bot_base import BaseBotServer

if TYPE_CHECKING:
    from adapters.feishu.notifier import FeishuNotifier


def _aes_decrypt(encrypt_key: str, ciphertext_b64: str) -> Dict[str, Any]:
    """Decrypt a Feishu AES-CBC encrypted payload.

    Feishu derives the AES key as ``SHA-256(encrypt_key)`` and uses the
    first 16 bytes of the ciphertext as the IV (CBC mode, PKCS7 padding).

    Returns the decrypted JSON body as a dict.

    Raises
    ------
    ValueError
        If decryption or JSON parsing fails.
    ImportError
        If the ``cryptography`` package is not installed.
    """
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives import padding as _padding
        from cryptography.hazmat.backends import default_backend
    except ImportError as exc:
        raise ImportError(
            "The 'cryptography' package is required for Feishu AES event decryption. "
            "Install it with: pip install cryptography"
        ) from exc

    # Key = SHA-256 of the encrypt_key string
    key = hashlib.sha256(encrypt_key.encode()).digest()

    try:
        raw = base64.b64decode(ciphertext_b64)
    except Exception as exc:
        raise ValueError(f"Failed to base64-decode Feishu ciphertext: {exc}") from exc

    if len(raw) < 16:
        raise ValueError("Feishu encrypted payload too short to contain IV.")

    iv, ciphertext = raw[:16], raw[16:]
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    decryptor = cipher.decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()

    unpadder = _padding.PKCS7(128).unpadder()
    plaintext = unpadder.update(padded) + unpadder.finalize()

    try:
        return json.loads(plaintext.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Feishu decrypted payload is not valid JSON: {exc}") from exc


class FeishuBotServer(BaseBotServer):

    channel_name = "feishu"

    def __init__(
        self,
        notifier: "FeishuNotifier",
        adapter: Any = None,
        verification_token: str = "",
        encrypt_key: str = "",
        host: str = "0.0.0.0",
        port: int = 8080,
    ) -> None:
        super().__init__(notifier, verification_token, host, port)
        self._adapter = adapter
        self._encrypt_key = encrypt_key

        if verification_token and not encrypt_key:
            warnings.warn(
                "FeishuBotServer is configured with verification_token only. "
                "In production, supply encrypt_key to enable AES-encrypted "
                "event verification as recommended by Feishu's open platform.",
                RuntimeWarning,
                stacklevel=2,
            )
        elif not verification_token and not encrypt_key:
            warnings.warn(
                "FeishuBotServer is configured with neither verification_token nor "
                "encrypt_key. All incoming POST requests will be accepted without "
                "authentication. This is unsafe in any non-local environment.",
                RuntimeWarning,
                stacklevel=2,
            )

    # ── Decrypt inbound payload when encrypt_key is set ──────────────────

    def _maybe_decrypt(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """Return the decrypted body if AES encryption is active, else *body* unchanged."""
        if not self._encrypt_key:
            return body
        encrypted = body.get("encrypt")
        if encrypted is None:
            # Feishu sends a plain JSON body for URL-verification challenges
            # even when encryption is enabled.
            return body
        return _aes_decrypt(self._encrypt_key, encrypted)

    # ── Feishu URL verification ──────────────────────────────────────────

    def _extract_challenge(self, body: Dict[str, Any]) -> Optional[str]:
        body = self._maybe_decrypt(body)
        if "challenge" not in body:
            return None
        if self._token and body.get("token") != self._token:
            return None
        return body["challenge"]

    # ── Parse im.message.receive_v1 ─────────────────────────────────────

    def _parse_event(self, body: Dict[str, Any]) -> Optional[Tuple[str, str, str]]:
        body = self._maybe_decrypt(body)
        if body.get("header", {}).get("event_type") != "im.message.receive_v1":
            return None
        # When using AES encryption the token is embedded in the decrypted
        # payload; fall back to the plain-token header check otherwise.
        if self._token:
            if body.get("header", {}).get("token") != self._token:
                return None
        event   = body.get("event", {})
        msg     = event.get("message", {})
        sender  = event.get("sender", {})
        open_id = sender.get("sender_id", {}).get("open_id", "")
        chat_id = msg.get("chat_id", "")
        if msg.get("message_type") != "text" or not open_id:
            return None
        try:
            text = json.loads(msg.get("content", "{}")).get("text", "").strip()
        except (json.JSONDecodeError, AttributeError):
            return None
        return open_id, chat_id, text

    # ── Reply ──

    def _reply(self, chat_id: str, text: str) -> None:
        try:
            self._notifier.send_text(chat_id, text)
        except Exception:
            pass
