# personal profile

Low-friction governance profile for individual users running a local agent.

## Key differences from other profiles

- **default_effect: allow** — unknown capabilities are allowed with a warning instead of denied.
- **write: allow** (with postcheck) — no approval required for file writes; the postcheck validator still runs.
- **execute: require_approval (user)** — the user (who is also the operator) is prompted before shell execution.
- **namespace: personal** — memories are stored under the "personal" namespace by default, keeping them separate from any other project namespaces on the same machine.
- **audit level: minimal** — events are recorded but not verbose, reducing noise for interactive use.

## When to use

Use this profile when you are running CGF on your own machine for personal productivity, note-taking agents, local coding assistants, or experimentation. Switch to `safe-local-assistant` or `coding-agent` if you want stricter boundaries.
