# Governance profile templates

CGF profile templates package governance defaults by scenario rather than by host version.

Each profile contains:

- `features.json`: layered enablement defaults
- `policy.json`: capability/risk policy rules
- `approval.json`: approval matrix for the scenario
- `memory.json`: memory backend, TTL, and sensitivity guidance
- `context.json`: context packing and ranking preferences
- `README.md`: scenario intent and deployment notes

These templates are host-agnostic. Adapters translate them to host-specific configuration.
