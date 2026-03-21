# CGF State Machine

Canonical lifecycle:

RECEIVE -> UNDERSTAND -> PLAN -> CLASSIFY_RISK -> AUTHORIZE -> EXECUTE -> POSTCHECK -> RESPOND -> COMPLETE

Failure branches:
- AUTHORIZE -> BLOCKED
- EXECUTE -> FAILED
- POSTCHECK -> RETRY
- POSTCHECK -> COMPENSATE
- RESPOND -> PARTIAL

Host runtimes may rename internal hooks, but adapters should preserve these semantics.
