# CGF Memory Model

CGF memory is governance-aware storage for durable facts that may be reused across tasks.

## Memory classes
- `user`: stable user preferences and opt-in facts
- `project`: durable project conventions, path rules, and approved procedures
- `episodic`: compact summaries of prior tasks or incidents
- `inference`: derived knowledge that requires explicit approval before storage

## Write policy
A memory candidate should be rejected when it is:
- low confidence
- missing source references
- a sensitive secret or credential
- an inference without explicit approval

## Retrieval policy
Memory retrieval should filter by:
- memory type
- required tags
- allowed sensitivity level
- result count
