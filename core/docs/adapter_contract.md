# Adapter contract

Every host adapter should implement these methods:

- `load_workspace_contract()`
- `read_runtime_capabilities()`
- `classify_tool_call(intent)`
- `request_approval(decision)`
- `issue_lease(policy_decision)`
- `execute_with_boundary(lease, intent)`
- `run_postcheck(execution_record)`
- `write_audit_event(event)`
- `emit_final_response(response)`

Optional methods:

- `rollback(execution_record)`
- `replay(request_id)`
- `register_hooks()`
