# Changelog

All notable changes to CGF are documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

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
