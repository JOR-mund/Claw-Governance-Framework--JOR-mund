# Architecture

CGF is split into two stable planes:

1. **Core plane**
   - schemas
   - policy semantics
   - state machine
   - validators
   - capability leases
   - audit model
2. **Adapter plane**
   - reads host runtime capabilities
   - translates host tools to CGF capabilities
   - requests approvals through host mechanisms
   - executes under host boundaries
   - emits host-compatible responses

The core plane should remain stable even when host versions change.
Adapters absorb host-specific drift.
