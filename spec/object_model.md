# CGF Object Model

This document defines the host-agnostic objects in CGF.

## Core objects
- TaskContract: user goal, scope, constraints, acceptance criteria, risk hint.
- ControlState: runtime task state across the governance state machine.
- ExecutionIntent: proposed action before authorization.
- PolicyDecision: governance decision (`allow`, `deny`, `require_approval`, `defer`).
- CapabilityLease: temporary execution authorization with scope, limits, and postcheck requirements.
- ExecutionRecord: the concrete action performed by a host adapter.
- ValidationReport: postcheck result and explanation.
- FinalResponse: structured user-facing result with facts and inferences.
- AuditEvent: append-only trace entry for replay, integrity, and observability.
