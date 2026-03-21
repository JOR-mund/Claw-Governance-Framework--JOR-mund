# CGF Roadmap v1

This roadmap tracks the next major framework milestones.

## Milestone 1 — Host-ready adapters

- [ ] OpenClaw adapter with full capability negotiation and postcheck integration
- [ ] QClaw adapter with full capability negotiation and postcheck integration
- [ ] Adapter integration test suite against mock host runtimes
- [ ] Adapter authoring guide with worked example

## Milestone 2 — Skill management

- [ ] Skill registry persistence (SQLite backend)
- [ ] Skill lifecycle hooks: install, enable, disable, uninstall
- [ ] Skill compatibility matrix across profiles and feature layers
- [ ] Policy-aware skill resolver (deny/allow/require_approval per skill)

## Milestone 3 — Durable storage

- [ ] SQLite audit store with replay support
- [ ] SQLite memory store with compaction and migration helpers
- [ ] Storage migration versioning under `core/storage/migrations/`
- [ ] Storage backend swap guide for custom persistence layers

## Milestone 4 — Observability

- [ ] Structured log emission from all pipeline steps
- [ ] Prometheus-compatible metric export endpoint
- [ ] Per-profile benchmark baselines
- [ ] Audit replay tooling for post-incident analysis

## Milestone 5 — Benchmarks

- [ ] Token budget benchmark with profile comparisons
- [ ] Retrieval benchmark (rule-based vs semantic)
- [ ] Fallback cost benchmark
- [ ] Published baseline numbers for `minimal`, `base`, `enhanced` layers

## Milestone 6 — Security hardening

- [ ] Memory poisoning detection integration test
- [ ] Context item source validation
- [ ] Trust boundary enforcement tests
- [ ] Signed policy file support (optional)
- [ ] Rate limiting hooks for approval workflows

## Long-term / future

- Plugin architecture for custom risk classifiers
- Multi-agent orchestration governance primitives
- Remote approval service integration
- Vector database backend for `enhanced` layer semantic retrieval
