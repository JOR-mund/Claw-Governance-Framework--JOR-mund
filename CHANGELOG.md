# Changelog

All notable changes to CGF are documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [0.4.0] — 2026-03-22

### Added

**`HeartbeatServer`** (`core/runtime/heartbeat_server.py`)
- Embedded HTTP server exposing `/health`, `/metrics`, `/sessions`, `POST /evict`
- `/health` returns 200 (ok) or 503 (degraded) with per-session liveness detail
- `/metrics` serves Prometheus text format for direct scraping
- `/sessions` lists all tracked sessions as JSON
- `POST /evict` triggers immediate stale-session eviction
- Daemon thread, zero external dependencies (stdlib `http.server` only)
- Context-manager and explicit `start()`/`stop()` lifecycle

**`HeartbeatStore`** (`core/runtime/heartbeat_store.py`)
- SQLite-backed persistence for ping history and session lifecycle records
- Tables: `heartbeat_pings` (per-ping rows) + `heartbeat_sessions` (upserted lifecycle)
- `attach(monitor, namespace)` — hooks into monitor via monkey-patch + stale callback
- `record_session` / `record_ping` / `record_eviction` — manual write API
- `get_pings(session_id, namespace, since, limit)` — filtered query
- `session_history(namespace, include_evicted, limit)` — session-level query
- `session_stats(session_id)` — ping_count, avg/max/min age_seconds
- `purge_pings(before)` — TTL cleanup of old records

**`HeartbeatNamespaceRouter`** (`core/runtime/heartbeat_namespace.py`)
- Multi-tenant router: one `HeartbeatMonitor` per namespace, fully isolated
- `namespace(name, timeout_seconds, audit_store)` — get-or-create monitor
- `global_metrics()` — aggregated counters + per-namespace breakdown
- `evict_all_stale()` — cross-namespace bulk eviction
- `list_all_sessions(only_stale)` — view sessions across all namespaces
- `add_stale_callback_all(cb)` — register callbacks on all existing monitors
- Convenience: `register`, `ping`, `is_alive` scoped by namespace name

**`HeartbeatCLI`** (`core/runtime/heartbeat_cli.py`)
- `cgf-heartbeat status` — health summary (HTTP or DB mode)
- `cgf-heartbeat list [--active-only]` — list sessions with text/JSON output
- `cgf-heartbeat evict` — trigger stale eviction via HTTP
- `cgf-heartbeat metrics` — print Prometheus text
- `cgf-heartbeat inspect <session_id>` — per-session stats + recent pings
- `cgf-heartbeat purge --before <ISO8601>` — delete old ping records
- Dual-mode: `--url` (HTTP API) or `--db` (direct SQLite access)
- Runnable as `python -m core.runtime.heartbeat_cli`

**SimpleAgent updates** (`simple_agent.py`)
- `heartbeat_db` param — path to SQLite heartbeat history DB
- `heartbeat_server_port` param — starts embedded `HeartbeatServer` on given port
- `shutdown()` also stops the HTTP server
- `heartbeat_store` attribute for direct store access

**Exports** (`core/runtime/__init__.py`)
- Added `HeartbeatServer`, `HeartbeatStore`, `HeartbeatNamespaceRouter`

**Tests** (`tests/test_heartbeat_v3.py`) — 45 new test cases

---

## [0.3.0] — 2026-03-22

### Added

**Heartbeat callbacks** (`core/runtime/heartbeat.py`)
- `add_stale_callback(callback)` / `remove_stale_callback(callback)` — register callables
  invoked per-session when `evict_stale()` detects a timeout
- Callbacks receive `(session_id: str, snapshot: dict)` and are called outside the
  monitor lock; individual callback failures are suppressed so eviction always completes

**Heartbeat audit integration**
- `HeartbeatMonitor(audit_store=...)` — accepts any object with a `.write(event)` method
- Writes `heartbeat.ping` event on every successful ping
- Writes `heartbeat.evict` event on every stale eviction
- Compatible with the existing `SQLiteAuditStore`; audit errors are swallowed

**Heartbeat metrics** (`HeartbeatMonitor.metrics()`)
- Live counters: `pings`, `evictions`, `stale_fires`, `registrations`
- Live gauges: `active_sessions`, `stale_sessions`, `timeout_seconds`

**`BackgroundHeartbeatRunner`** (`core/runtime/heartbeat_runner.py`)
- Daemon thread that ticks the monitor at a configurable `tick_interval`
- `auto_ping_sessions=True` — pings every alive session each tick to keep them fresh
- `on_tick` — callback receives a summary dict after each tick
- Context-manager and explicit `start()`/`stop()` lifecycle

**`HeartbeatMetricsExporter`** (`core/runtime/heartbeat_metrics.py`)
- `to_prometheus_text()` — Prometheus text exposition format (v0.0.4)
- `to_dict()` — plain dict with `scraped_at`, `prefix`, `labels`, `metrics`
- `flush_into_counter_registry(cr)` — pushes counters into a CGF `CounterRegistry`
- Configurable prefix (default `cgf_heartbeat`) and fixed label set

**SimpleAgent updates** (`simple_agent.py`)
- `auto_heartbeat: bool` — starts `BackgroundHeartbeatRunner` automatically
- `heartbeat_tick: float` — runner tick interval (default 30 s)
- `metrics()` — plain-dict metrics snapshot
- `prometheus_metrics()` — Prometheus text for the session
- `shutdown()` — stops runner + unregisters session

**Tests** (`tests/test_heartbeat_v2.py`) — 47 new test cases

---

## [0.2.0] — 2026-03-22

### Added

**Heartbeat mechanism** (`core/runtime/heartbeat.py`)
- `HeartbeatMonitor` — thread-safe session tracker with configurable `timeout_seconds`
- `ping(session_id, lease=None)` — records a heartbeat; optionally validates lease expiry
- `register(session_id, metadata)` / `unregister(session_id)` — session lifecycle
- `is_alive(session_id)` / `is_stale(session_id)` — liveness queries
- `status(session_id)` — full snapshot dict (last_seen, age_seconds, alive, metadata)
- `list_sessions(only_stale=False)` — enumerate all tracked sessions
- `evict(session_id)` / `evict_stale()` — manual and bulk cleanup
- `reset()` — clear all sessions (useful in tests)
- `LeaseExpiredError` — raised by `ping()` when a supplied lease has expired
- `SessionNotFoundError` — raised when an operation targets an unregistered session
- `default_monitor` — module-level default instance (60 s timeout) for quick use
- Exported from `core.runtime` alongside existing runtime symbols

**SimpleAgent integration** (`simple_agent.py`)
- New `heartbeat_timeout` parameter (default 300 s) on `SimpleAgent.__init__`
- Session registered in `HeartbeatMonitor` on agent construction
- `run()` pings the monitor at entry and again after lease issuance with lease validation
- Expired-lease mid-run returns a `"blocked"` result with an explanatory warning
- `heartbeat_status()` — convenience method returning the session health snapshot

**Tests** (`tests/test_heartbeat.py`)
- 35 unit tests covering construction, registration, ping, lease validation,
  staleness, eviction, listing, reset, thread-safety, and SimpleAgent integration

---

## [0.1.0] — 2026-03-21

### Added

**Core governance plane**
- `TaskContract`, `ExecutionIntent`, `ControlState` data models
- Risk router (fast / deep track classification)
- Policy engine with rule matching and permissive fallback
- Capability lease issuance
- Pre- and post-check validators
- Audit event model and SQLite audit store

**Memory layer**
- In-memory reference store (`core/memory/store.py`)
- JSONL-backed persistent memory store (`core/memory/persistent_store.py`)
- SQLite-backed memory store (`core/storage/sqlite_memory_store.py`)
- TTL-aware memory models and eviction helpers
- Conflict detector and write policy
- Semantic retrieval extension points

**Context layer**
- Context selector, ranker, pruner, token budgeter, and compact summarizer
- Semantic ranking extension point (adapter-provided embeddings)

**Skill management**
- Skill registry, lifecycle, resolver, and compatibility checker
- Policy integration for skill execution

**Metrics and storage**
- Counters, timers, and token stat collectors
- Prometheus-style exporters
- Replay store for audit replay

**Adapters**
- `BaseClawAdapter` — reference implementation
- `OpenClawAdapter` — OpenClaw host mapping
- `QClawAdapter` — QClaw host mapping

**Profiles**
- `personal`, `coding-agent`, `ops-agent`, `messaging-bot`, `enterprise-review-mode`, `safe-local-assistant`
- Feature layer presets: `minimal`, `base`, `enhanced`

**Developer experience**
- `SimpleAgent` one-call facade with SQLite memory persistence
- `cgf_init.py` interactive setup wizard
- `scripts/demo_smoke.py` end-to-end smoke demo
- 15 test modules covering all subsystems
- Benchmark suite: token, retrieval, fallback, profile comparison
- GitHub Actions CI pipeline

**Documentation**
- Architecture, usage, layered enablement, failure modes, profile templates
- Security: threat model, trust boundaries, attack surfaces, memory poisoning, fallback safety rules
- Formal specs: policy semantics, adapter contract, state machine, object model, failure modes
- Host integration and operations guides

**Schemas**
- JSON Schema definitions for all CGF objects (13 schemas)
- JSON Schema definitions for policy, approval matrix, risk model, feature layers
