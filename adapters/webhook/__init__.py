"""
adapters.webhook
~~~~~~~~~~~~~~~~

Generic outgoing-webhook notifier for CGF-CLAW.

POSTs a JSON payload to any HTTP(S) endpoint. Compatible with:
- Custom internal alert systems
- Make / Zapier / n8n webhooks
- Microsoft Teams incoming webhooks
- Discord webhooks
- PagerDuty Events API
- Any service that accepts a POST with a JSON body

Quick start::

    from adapters.webhook import WebhookNotifier

    # Plain text in a JSON envelope
    notifier = WebhookNotifier(url="https://hooks.example.com/abc123")
    notifier.send_text("", "Alert: session timed out")

    # Custom payload template
    notifier = WebhookNotifier(
        url="https://discord.com/api/webhooks/xxx/yyy",
        payload_template={"content": "{text}"},   # Discord format
    )

    # Microsoft Teams
    notifier = WebhookNotifier(
        url="https://xxx.webhook.office.com/webhookb2/...",
        payload_template={"text": "{text}"},
    )
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

from core.runtime.notifier_base import BaseNotifier

# Default payload — override with ``payload_template``
_DEFAULT_TEMPLATE: Dict[str, Any] = {
    "source":  "cgf-claw",
    "message": "{text}",
}


class WebhookNotifier(BaseNotifier):
    """
    Parameters
    ----------
    url : str
        Webhook endpoint URL.
    payload_template : dict, optional
        JSON template for the request body.  The string ``{text}`` in any
        *value* is replaced with the message text at send time.
        Default: ``{"source": "cgf-claw", "message": "{text}"}``.
    headers : dict, optional
        Extra HTTP headers (e.g. ``{"Authorization": "Bearer …"}``).
    destination : str
        Ignored (target is fixed by the URL); kept for interface compat.
    timeout : float
    """

    channel_name = "webhook"

    def __init__(
        self,
        url: str,
        payload_template: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        destination: str = "",
        timeout: float = 10.0,
    ) -> None:
        self._url      = url
        self._template = payload_template if payload_template is not None else _DEFAULT_TEMPLATE
        self._headers  = headers or {}
        self._timeout  = timeout

    @staticmethod
    def _replace(obj: Any, text: str) -> Any:
        """Recursively substitute ``{text}`` in string values."""
        if isinstance(obj, str):
            return obj.replace("{text}", text)
        if isinstance(obj, dict):
            return {k: WebhookNotifier._replace(v, text) for k, v in obj.items()}
        if isinstance(obj, list):
            return [WebhookNotifier._replace(v, text) for v in obj]
        return obj

    def send_text(self, destination: str, text: str, **kwargs: Any) -> Dict[str, Any]:
        payload = self._replace(self._template, text)
        data    = json.dumps(payload).encode("utf-8")
        hdrs    = {"Content-Type": "application/json; charset=utf-8"}
        hdrs.update(self._headers)
        req = urllib.request.Request(self._url, data=data, headers=hdrs, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                body = r.read()
                try:
                    return json.loads(body)
                except json.JSONDecodeError:
                    return {"raw": body.decode("utf-8", errors="replace")}
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Webhook HTTP {e.code}: {e.read().decode()}") from e


__all__ = ["WebhookNotifier"]
