"""
core.runtime.heartbeat_metrics
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Prometheus text-format exporter for ``HeartbeatMonitor`` metrics.

The exporter reads the live ``monitor.metrics()`` snapshot and renders it
as Prometheus exposition format (text/plain; version=0.0.4), which can be
scraped directly by a Prometheus server or Pushgateway.

Usage::

    from core.runtime.heartbeat import HeartbeatMonitor
    from core.runtime.heartbeat_metrics import HeartbeatMetricsExporter

    monitor  = HeartbeatMonitor(timeout_seconds=60)
    exporter = HeartbeatMetricsExporter(monitor, labels={"env": "prod"})

    # Render Prometheus text:
    print(exporter.to_prometheus_text())

    # Or get a plain dict for JSON APIs / existing metric pipelines:
    print(exporter.to_dict())

    # Integrate with CGF's existing CounterRegistry / export_metrics_snapshot:
    from core.metrics import CounterRegistry, export_metrics_snapshot, TimerRegistry, TokenStats
    cr = CounterRegistry()
    exporter.flush_into_counter_registry(cr)
    snapshot = export_metrics_snapshot(
        counters=cr.snapshot(), timers={}, tokens={}
    )

Prometheus metric names
-----------------------
All metrics are prefixed with ``cgf_heartbeat_`` by default.

``cgf_heartbeat_pings_total``           Counter — total successful pings
``cgf_heartbeat_evictions_total``       Counter — total evicted sessions
``cgf_heartbeat_stale_fires_total``     Counter — total on-stale callback calls
``cgf_heartbeat_registrations_total``   Counter — total registered sessions
``cgf_heartbeat_active_sessions``       Gauge   — currently tracked sessions
``cgf_heartbeat_stale_sessions``        Gauge   — currently stale sessions
``cgf_heartbeat_timeout_seconds``       Gauge   — configured timeout
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .heartbeat import HeartbeatMonitor


# ---------------------------------------------------------------------------
# Metric descriptors
# ---------------------------------------------------------------------------

_METRIC_HELP: Dict[str, tuple[str, str]] = {
    # name: (type, help text)
    "pings_total":         ("counter", "Total successful heartbeat pings recorded."),
    "evictions_total":     ("counter", "Total sessions evicted (manual + stale)."),
    "stale_fires_total":   ("counter", "Total on-stale callback invocations."),
    "registrations_total": ("counter", "Total new sessions registered."),
    "active_sessions":     ("gauge",   "Number of currently tracked sessions."),
    "stale_sessions":      ("gauge",   "Number of tracked but timed-out sessions."),
    "timeout_seconds":     ("gauge",   "Configured staleness timeout in seconds."),
}

# Mapping from metrics() dict key → Prometheus suffix
_KEY_MAP: Dict[str, str] = {
    "pings":            "pings_total",
    "evictions":        "evictions_total",
    "stale_fires":      "stale_fires_total",
    "registrations":    "registrations_total",
    "active_sessions":  "active_sessions",
    "stale_sessions":   "stale_sessions",
    "timeout_seconds":  "timeout_seconds",
}


# ---------------------------------------------------------------------------
# Exporter
# ---------------------------------------------------------------------------

class HeartbeatMetricsExporter:
    """
    Renders HeartbeatMonitor metrics in Prometheus text exposition format.

    Parameters
    ----------
    monitor : HeartbeatMonitor
        The monitor whose ``metrics()`` snapshot is exported.
    prefix : str
        Metric name prefix.  Default: ``"cgf_heartbeat"``.
    labels : dict, optional
        Fixed label set applied to every metric, e.g. ``{"env": "prod"}``.
    """

    def __init__(
        self,
        monitor: HeartbeatMonitor,
        prefix: str = "cgf_heartbeat",
        labels: Optional[Dict[str, str]] = None,
    ) -> None:
        self._monitor = monitor
        self._prefix = prefix
        self._labels = labels or {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        """
        Return the current metrics snapshot as a plain dict, augmented with
        ``scraped_at`` (ISO-8601 UTC timestamp) and ``labels``.
        """
        raw = self._monitor.metrics()
        out: Dict[str, Any] = {
            "scraped_at": datetime.now(timezone.utc).isoformat(),
            "prefix": self._prefix,
            "labels": self._labels,
            "metrics": {},
        }
        for key, suffix in _KEY_MAP.items():
            if key in raw:
                out["metrics"][f"{self._prefix}_{suffix}"] = raw[key]
        return out

    def to_prometheus_text(self) -> str:
        """
        Render metrics in Prometheus text exposition format (version 0.0.4).

        The output is suitable for serving directly from an HTTP endpoint that
        Prometheus scrapes, or for pushing to a Pushgateway.
        """
        raw = self._monitor.metrics()
        label_str = _render_labels(self._labels)
        lines: list[str] = [
            f"# HELP {self._prefix}_scrape_timestamp_seconds "
            "Unix timestamp of the most recent scrape.",
            f"# TYPE {self._prefix}_scrape_timestamp_seconds gauge",
            f"{self._prefix}_scrape_timestamp_seconds{label_str} "
            f"{datetime.now(timezone.utc).timestamp():.3f}",
        ]

        for key, suffix in _KEY_MAP.items():
            value = raw.get(key)
            if value is None:
                continue
            metric_name = f"{self._prefix}_{suffix}"
            mtype, help_text = _METRIC_HELP.get(suffix, ("untyped", ""))
            lines.append(f"# HELP {metric_name} {help_text}")
            lines.append(f"# TYPE {metric_name} {mtype}")
            lines.append(f"{metric_name}{label_str} {value}")

        lines.append("")  # trailing newline required by spec
        return "\n".join(lines)

    def flush_into_counter_registry(self, registry: Any) -> None:
        """
        Push counter metrics into a CGF ``CounterRegistry`` instance.

        Only counter-type metrics (pings, evictions, stale_fires,
        registrations) are flushed; gauges are skipped because the
        CounterRegistry is accumulation-only.

        Parameters
        ----------
        registry : CounterRegistry
            An instance of ``core.metrics.CounterRegistry``.
        """
        raw = self._monitor.metrics()
        counter_keys = {"pings", "evictions", "stale_fires", "registrations"}
        for key, suffix in _KEY_MAP.items():
            if key not in counter_keys:
                continue
            value = raw.get(key, 0)
            metric_name = f"{self._prefix}_{suffix}"
            if value > 0:
                registry.inc(metric_name, value)


# ---------------------------------------------------------------------------
# Label rendering helper
# ---------------------------------------------------------------------------

def _render_labels(labels: Dict[str, str]) -> str:
    """Render a label dict as a Prometheus label string, e.g. ``{env="prod"}``."""
    if not labels:
        return ""
    parts = [f'{k}="{v}"' for k, v in sorted(labels.items())]
    return "{" + ",".join(parts) + "}"
