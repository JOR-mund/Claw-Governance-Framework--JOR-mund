# Failure modes and fallback semantics

CGF defines failure handling as a host-agnostic governance concern. Hosts and adapters may differ in capabilities, but the framework should produce predictable outcomes under failure.

## Failure classes

- **capability_missing**: requested host feature is unavailable.
- **dependency_unavailable**: optional subsystem (semantic backend, persistent store, approval service) cannot be reached.
- **data_invalid**: schema or policy payload is malformed.
- **execution_failed**: tool execution failed after authorization.
- **validation_failed**: postcheck or final validation rejected the result.
- **budget_exceeded**: token or tool-call budget has been exhausted.
- **approval_timeout**: approval did not complete inside the allowed window.
- **rollback_unavailable**: rollback was requested but the host cannot perform it.

## Fallback actions

- **block**: halt the flow and return a blocked response.
- **retry**: retry the same step, usually with bounded attempts.
- **degrade**: switch to a safer but lower-quality mode.
- **partial**: return a partial response with explicit remaining risk.
- **switch_mode**: move from fast track to deep track or disable an optional subsystem.
- **audit_only**: record the event and avoid further side effects.

## Recommended defaults

- capability_missing -> degrade if an optional feature exists, otherwise block
- dependency_unavailable -> degrade to a lighter subsystem when possible
- data_invalid -> block
- execution_failed -> retry for read-only or idempotent actions, otherwise block
- validation_failed -> partial or block depending on risk
- budget_exceeded -> partial
- approval_timeout -> block
- rollback_unavailable -> audit_only + block further high-risk steps
