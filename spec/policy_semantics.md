# CGF Policy Semantics

Policy rules operate on host-agnostic capabilities:
- read
- write
- execute
- communicate
- delegate
- admin

Effects:
- allow
- deny
- require_approval
- require_constraints
- defer

A host adapter translates these semantics into host-native configuration or runtime controls.
