# Failure modes and fallback

CGF uses explicit fallback strategies so cross-host deployments degrade safely when a capability, subsystem, or validation step fails.

The reference implementation exposes:

- `core/runtime/error_policy.py` for the host-agnostic fallback matrix
- `core/runtime/fallbacks.py` for applying a fallback decision to runtime state

Use these helpers to keep semantic ranking, memory backends, and approval workflows optional instead of hard dependencies.
