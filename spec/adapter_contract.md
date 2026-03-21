# CGF Adapter Contract

Every adapter should implement:
- load_workspace_contract()
- negotiate_capabilities()
- read_runtime_capabilities()
- classify_tool_call(intent)
- request_approval(decision)
- issue_lease(lease)
- execute_with_boundary(lease, intent)
- run_postcheck(execution_record)
- write_audit_event(event)
- emit_final_response(response)

Optional extensions:
- rollback(execution_record)
- replay(request_id)
- semantic_backend_status()
