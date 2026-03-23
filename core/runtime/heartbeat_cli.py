#!/usr/bin/env python3
"""
cgf heartbeat CLI
~~~~~~~~~~~~~~~~~

Command-line tool for inspecting and managing CGF heartbeat sessions.

Usage
-----
    python -m core.runtime.heartbeat_cli --help

    # Show all active sessions
    cgf-heartbeat status

    # Show sessions in a specific namespace
    cgf-heartbeat status --namespace prod

    # Evict all stale sessions
    cgf-heartbeat evict

    # List sessions as JSON
    cgf-heartbeat list --format json

    # Show Prometheus metrics
    cgf-heartbeat metrics

    # Show stats for a specific session
    cgf-heartbeat inspect <session_id>

    # Connect to a running agent's HTTP server
    cgf-heartbeat status --url http://localhost:9101

The CLI can operate in two modes:

1. **HTTP mode** (``--url``): connects to a running ``HeartbeatServer`` and
   fetches data via its REST endpoints.  No local monitor is required.

2. **In-process mode** (default): instantiates a ``HeartbeatStore`` pointed
   at the default DB path and reads recorded history directly.

Running as a module::

    python -m core.runtime.heartbeat_cli status
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

# Allow running from repo root without installing.
_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_DEFAULT_DB = Path.home() / ".cgfwork" / "heartbeat.db"
_DEFAULT_URL = "http://127.0.0.1:9101"


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _http_get(url: str) -> Any:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8")), resp.status
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return json.loads(body) if body else {"error": str(exc)}, exc.code
    except Exception as exc:
        return {"error": str(exc)}, -1


def _http_post(url: str) -> Any:
    req = urllib.request.Request(url, method="POST", data=b"")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8")), resp.status
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return json.loads(body) if body else {"error": str(exc)}, exc.code
    except Exception as exc:
        return {"error": str(exc)}, -1


def _http_text(url: str) -> str:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.read().decode("utf-8")
    except Exception as exc:
        return f"# ERROR: {exc}\n"


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

def _print_json(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _table(rows: list[dict], columns: list[str]) -> None:
    if not rows:
        print("  (no sessions)")
        return
    widths = {c: max(len(c), max((len(str(r.get(c, ""))) for r in rows), default=0)) for c in columns}
    header = "  ".join(c.ljust(widths[c]) for c in columns)
    sep    = "  ".join("-" * widths[c] for c in columns)
    print(header)
    print(sep)
    for row in rows:
        print("  ".join(str(row.get(c, "")).ljust(widths[c]) for c in columns))


# ---------------------------------------------------------------------------
# Command implementations
# ---------------------------------------------------------------------------

def cmd_status(args: argparse.Namespace) -> int:
    """Show a health summary of active sessions."""
    if args.url:
        data, code = _http_get(f"{args.url}/health")
        if "error" in data and code == -1:
            print(f"ERROR: Cannot connect to {args.url} — {data['error']}", file=sys.stderr)
            return 1
        status = data.get("status", "?")
        active = data.get("active_sessions", 0)
        stale  = data.get("stale_sessions", 0)
        color  = "\033[92m" if status == "ok" else "\033[91m"
        reset  = "\033[0m"
        print(f"Status : {color}{status.upper()}{reset}")
        print(f"Active : {active} sessions")
        print(f"Stale  : {stale} sessions")
        sessions = data.get("sessions", [])
        if args.format == "json":
            _print_json(data)
        else:
            _table(
                sessions,
                ["session_id", "alive", "age_seconds", "last_seen"],
            )
        return 0 if status == "ok" else 2

    # In-process mode
    from core.runtime.heartbeat_store import HeartbeatStore
    db = args.db or str(_DEFAULT_DB)
    if not Path(db).exists():
        print(f"No heartbeat DB found at {db}. Start an agent first.", file=sys.stderr)
        return 1
    store = HeartbeatStore(db)
    history = store.session_history(
        namespace=args.namespace or None,
        include_evicted=False,
    )
    print(f"Active sessions in '{args.namespace or 'all namespaces'}':")
    if args.format == "json":
        _print_json(history)
    else:
        _table(history, ["session_id", "namespace", "registered_at", "last_ping_at"])
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """List sessions (active and/or evicted)."""
    if args.url:
        data, _ = _http_get(f"{args.url}/sessions")
        sessions = data.get("sessions", data)
        if args.format == "json":
            _print_json(sessions)
        else:
            _table(sessions, ["session_id", "alive", "age_seconds", "last_seen"])
        return 0

    from core.runtime.heartbeat_store import HeartbeatStore
    db = args.db or str(_DEFAULT_DB)
    store = HeartbeatStore(db)
    history = store.session_history(
        namespace=args.namespace or None,
        include_evicted=not args.active_only,
    )
    if args.format == "json":
        _print_json(history)
    else:
        cols = ["session_id", "namespace", "registered_at", "last_ping_at",
                "evicted_at", "eviction_reason"]
        _table(history, cols)
    return 0


def cmd_evict(args: argparse.Namespace) -> int:
    """Evict all stale sessions."""
    if args.url:
        data, _ = _http_post(f"{args.url}/evict")
        evicted = data.get("evicted", [])
        count   = data.get("count", len(evicted))
        print(f"Evicted {count} stale session(s).")
        if args.format == "json":
            _print_json(data)
        else:
            for sid in evicted:
                print(f"  - {sid}")
        return 0

    print("Evict command requires --url pointing to a running HeartbeatServer.", file=sys.stderr)
    return 1


def cmd_metrics(args: argparse.Namespace) -> int:
    """Print Prometheus metrics."""
    if args.url:
        text = _http_text(f"{args.url}/metrics")
        print(text, end="")
        return 0

    from core.runtime.heartbeat import HeartbeatMonitor
    from core.runtime.heartbeat_store import HeartbeatStore
    from core.runtime.heartbeat_metrics import HeartbeatMetricsExporter
    db = args.db or str(_DEFAULT_DB)
    store = HeartbeatStore(db)
    count = store.ping_count()
    # Reconstruct a dummy monitor to expose stored totals.
    monitor = HeartbeatMonitor(timeout_seconds=60)
    exp = HeartbeatMetricsExporter(monitor)
    print(f"# Heartbeat DB: {db}")
    print(f"# Total pings recorded: {count}")
    print(exp.to_prometheus_text(), end="")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    """Show detailed stats for a specific session."""
    session_id = args.session_id
    if args.url:
        # Fetch from sessions endpoint and filter.
        data, _ = _http_get(f"{args.url}/sessions")
        sessions = data.get("sessions", [])
        match = [s for s in sessions if s.get("session_id", "").startswith(session_id)]
        if not match:
            print(f"Session '{session_id}' not found.", file=sys.stderr)
            return 1
        _print_json(match[0] if len(match) == 1 else match)
        return 0

    from core.runtime.heartbeat_store import HeartbeatStore
    db = args.db or str(_DEFAULT_DB)
    store = HeartbeatStore(db)
    stats = store.session_stats(session_id)
    if not stats:
        print(f"Session '{session_id}' not found in DB.", file=sys.stderr)
        return 1
    if args.format == "json":
        _print_json(stats)
    else:
        for k, v in stats.items():
            print(f"  {k:<22} {v}")
        recent_pings = store.get_pings(session_id=session_id, limit=5)
        if recent_pings:
            print("\n  Recent pings:")
            _table(recent_pings, ["ping_id", "pinged_at", "age_seconds"])
    return 0


def cmd_purge(args: argparse.Namespace) -> int:
    """Purge old ping records from the DB."""
    from core.runtime.heartbeat_store import HeartbeatStore
    db = args.db or str(_DEFAULT_DB)
    store = HeartbeatStore(db)
    deleted = store.purge_pings(before=args.before)
    print(f"Purged {deleted} ping record(s) before {args.before}.")
    return 0


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cgf-heartbeat",
        description="CGF Heartbeat CLI — inspect and manage agent sessions.",
    )
    parser.add_argument(
        "--url",
        metavar="URL",
        help=f"HeartbeatServer base URL (default: {_DEFAULT_URL}). "
             "When set, all commands use the HTTP API.",
        default=None,
    )
    parser.add_argument(
        "--db",
        metavar="PATH",
        help=f"Path to the heartbeat SQLite DB (default: {_DEFAULT_DB}).",
        default=None,
    )
    parser.add_argument(
        "--namespace", "-n",
        metavar="NAME",
        help="Filter by namespace.",
        default=None,
    )
    parser.add_argument(
        "--format", "-f",
        choices=["text", "json"],
        default="text",
        help="Output format (default: text).",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # status
    p_status = sub.add_parser("status", help="Show health summary.")
    p_status.set_defaults(func=cmd_status)

    # list
    p_list = sub.add_parser("list", help="List sessions.")
    p_list.add_argument("--active-only", action="store_true",
                        help="Only show non-evicted sessions.")
    p_list.set_defaults(func=cmd_list)

    # evict
    p_evict = sub.add_parser("evict", help="Evict all stale sessions.")
    p_evict.set_defaults(func=cmd_evict)

    # metrics
    p_metrics = sub.add_parser("metrics", help="Print Prometheus metrics.")
    p_metrics.set_defaults(func=cmd_metrics)

    # inspect
    p_inspect = sub.add_parser("inspect", help="Show stats for a session.")
    p_inspect.add_argument("session_id", help="Session ID (prefix match supported).")
    p_inspect.set_defaults(func=cmd_inspect)

    # purge
    p_purge = sub.add_parser("purge", help="Purge old ping records.")
    p_purge.add_argument(
        "--before",
        required=True,
        metavar="ISO8601",
        help="Delete pings with pinged_at before this timestamp.",
    )
    p_purge.set_defaults(func=cmd_purge)

    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
