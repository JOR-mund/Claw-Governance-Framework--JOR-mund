# CGF — Claw Governance Framework

[![validate](https://github.com/JOR-mund/cgf-claw-framework/actions/workflows/validate.yml/badge.svg)](https://github.com/JOR-mund/cgf-claw-framework/actions/workflows/validate.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A **host-agnostic governance framework** for local agent systems built on Claw-style runtimes.

CGF separates the core governance model from host adapters so the same policy, state, approval, validation, and audit concepts can be mapped onto OpenClaw, QClaw, and other Claw-derived runtimes — without binding to any single host version or plugin API.

---

## Why CGF?

| Problem | CGF's answer |
|---|---|
| Governance logic breaks when the host runtime updates | Core plane stays stable; adapters absorb host drift |
| Agents hallucinate or drift across long tasks | Structured state + validated output reduces logical drift |
| Execution risk from unchecked tool calls | Capability leases, boundary checks, approval gates, audit events |
| Hard to deploy the same agent across different environments | Scenario profiles package all defaults into one folder |

---

## Repository layout

```
cgf-claw-framework/
├── core/                        # Stable governance plane
│   ├── context/                 # Context selection, ranking, pruning, token budgeting
│   ├── docs/                    # Internal design references
│   ├── examples/                # Sample policy, skill registry, task contract, memory records
│   ├── memory/                  # Memory models, write policy, retrieval, TTL, eviction
│   ├── metrics/                 # Counters, timers, token stats, exporters
│   ├── policy/                  # JSON schemas: governance policy, approval matrix, risk model
│   ├── runtime/                 # Policy engine, control state, leases, audit, validators
│   ├── schemas/                 # JSON schemas for all CGF objects
│   ├── skills/                  # Skill registry, lifecycle, resolver, compatibility
│   └── storage/                 # SQLite audit + memory stores, replay store
├── adapters/                    # Host-specific translation layer
│   ├── base/                    # BaseClawAdapter — reference implementation
│   ├── openclaw/                # OpenClaw adapter + example mapping
│   └── qclaw/                   # QClaw adapter + example mapping
├── profiles/                    # Scenario governance profiles
│   ├── personal/                # Personal assistant defaults
│   ├── coding-agent/            # Local coding helper
│   ├── ops-agent/               # Ops / automation tasks
│   ├── messaging-bot/           # Messaging bot
│   ├── enterprise-review-mode/  # Enterprise with approval gates
│   ├── safe-local-assistant/    # Locked-down local assistant
│   ├── base/                    # Base feature layer defaults
│   ├── minimal/                 # Minimal feature layer defaults
│   └── enhanced/                # Enhanced (semantic) feature layer defaults
├── benchmarks/                  # Token, retrieval, fallback, and profile benchmarks
├── docs/                        # Architecture, usage, failure modes, security
│   └── security/                # Threat model, trust boundaries, attack surfaces
├── scripts/                     # Utility scripts (demo_smoke.py)
├── spec/                        # Formal specs: policy semantics, adapter contract, state machine
├── tests/                       # Full test suite (15 test modules)
├── cgf_init.py                  # Interactive setup wizard
├── simple_agent.py              # One-call facade for personal use
└── pyproject.toml
```

---

## Quick start

**Requirements:** Python 3.10+, no third-party dependencies for the core layer.

### 1 — Clone and run the tests

```bash
git clone https://github.com/JOR-mund/cgf-claw-framework.git
cd cgf-claw-framework
python -m unittest discover -s tests -v
```

### 2 — Run the smoke demo

```bash
python scripts/demo_smoke.py
```

### 3 — Interactive setup wizard (personal use)

```bash
python cgf_init.py
```

The wizard asks a few plain-language questions and generates a ready-to-use profile directory and a starter script.

### 4 — Use the `SimpleAgent` facade

```python
from simple_agent import SimpleAgent

agent = SimpleAgent()                         # uses profiles/personal by default
print(agent.summary())

# Store a memory (persists to ~/.cgfwork/memory.db across sessions)
agent.remember("Prefer concise answers.", tags=["style"])

# Run a governed action
result = agent.run("Read workspace/readme.md", capability="read")
print(result["status"], result.get("warning"))

# Recall memories
for hit in agent.recall("concise"):
    print(hit.content)

# Use a different profile
agent = SimpleAgent(profile_dir="profiles/coding-agent")
result = agent.run("Run pytest", capability="execute", risk_hint="medium")
```

---

## Core concepts

### The governance pipeline

```
TaskContract
    → ControlState      (build_control_state)
    → RiskRouter        (fast / deep track)
    → PolicyEngine      (evaluate_policy)
    → CapabilityLease   (issue_capability_lease)
    → Adapter           (execute_with_boundary)
    → Validator         (validate_execution_record)
    → AuditEvent        (emit)
    → FinalResponse     (validate_final_response)
```

See `docs/USAGE.md` for the full step-by-step flow and `docs/ARCHITECTURE.md` for the two-plane design.

### Feature layers

CGF supports three resource tiers so hosts can trade off quality against cost:

| Layer | Durable memory | Semantic ranking | Recommended for |
|---|---|---|---|
| `minimal` | ✗ | ✗ | Lowest footprint, ephemeral agents |
| `base` | ✓ | ✗ | Default — best trade-off for local deployments |
| `enhanced` | ✓ | ✓ | Long-running agents with cross-session semantic recall |

Configure via `profiles/*/features.json`. See `docs/LAYERED_ENABLEMENT.md`.

### Governance profiles

Each profile folder contains five JSON files that adapters translate into host-specific runtime settings:

| File | Purpose |
|---|---|
| `features.json` | Layer selection and feature flags |
| `policy.json` | Capability/risk rules and default effect |
| `approval.json` | Approval levels and prompts |
| `memory.json` | Namespace, TTL, sensitivity, max records |
| `context.json` | Token budget, ranking weights, phases |

See `docs/PROFILE_TEMPLATES.md` for authoring guidance.

### Failure and fallback

The framework degrades gracefully when optional subsystems (semantic ranking, memory backends, approval workflows) are unavailable. See `spec/failure_modes.md` and `docs/FAILURE_AND_FALLBACK.md`.

---

## Writing an adapter

Subclass `adapters.base.adapter.BaseClawAdapter` and implement three methods:

```python
from adapters.base.adapter import BaseClawAdapter

class MyHostAdapter(BaseClawAdapter):
    def execute_with_boundary(self, lease, intent):
        # run the action under host boundary checks
        ...

    def request_approval(self, decision):
        # return {"status": "approved"} or {"status": "pending"}
        ...

    def run_postcheck(self, execution_record):
        # return {"passed": True/False, "violations": [...]}
        ...
```

See `docs/adapter_contract.md` for the canonical adapter contract index, plus `core/docs/adapter_contract.md` and `spec/adapter_contract.md` for the detailed contract text. Reference implementations live in `adapters/openclaw/adapter.py` and `adapters/qclaw/adapter.py`.

---

## Security

The threat model covers tool injection, prompt/context poisoning, memory poisoning, and unsafe fallback behavior. See `docs/security/` for the full documentation:

- `threat_model.md` — primary threat categories and mitigations
- `trust_boundaries.md` — what CGF trusts and what it doesn't
- `attack_surfaces.md` — enumerated attack surfaces
- `memory_poisoning.md` — memory-specific threat guidance
- `fallback_safety_rules.md` — safe degradation rules

---

## Running benchmarks

```bash
python benchmarks/token_benchmark.py
python benchmarks/retrieval_benchmark.py
python benchmarks/fallback_benchmark.py
python benchmarks/profile_comparison.py
```

See `benchmarks/README.md` for interpretation guidance.

---

## Test suite

```bash
python -m unittest discover -s tests -v
```

Covers: core flow, memory + context, memory conflicts, memory TTL + semantic, persistent memory, skill management, governance profiles, layered enablement, failure fallbacks, adapter negotiation, storage + metrics, scenario flows, and benchmarks/docs.

---

## Contributing

1. Fork the repo and create a feature branch.
2. Add or update tests under `tests/` — all existing tests must continue to pass.
3. Run `python -m unittest discover -s tests -v` locally before opening a PR.
4. Open a pull request with a clear description of the change and motivation.

The CI pipeline (`.github/workflows/validate.yml`) runs on every push and pull request.

---

## Roadmap

See `docs/ROADMAP_v1.md` for planned milestones: host-ready adapters, skill management, durable storage, observability, benchmarks, and security hardening.

---

## License

[MIT](LICENSE) — Copyright (c) 2026
