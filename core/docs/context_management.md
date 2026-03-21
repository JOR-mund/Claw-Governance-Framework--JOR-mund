# CGF Context Management

CGF separates context management from host runtime APIs so the same packing logic can be reused across OpenClaw, QClaw, and other Claw-derived systems.

## Stages
1. Select relevant items for the current phase and risk track.
2. Allocate a token budget by track.
3. Prune low-priority or stale items until the budget fits.
4. Summarize long tails into compact notes.

## Priority guidance
- Keep constraints, approvals, and current evidence first.
- Keep working state next.
- Compress or drop stale brainstorming and completed subtasks.
- Preserve response margin so the host can still answer.
