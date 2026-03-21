# Layered enablement

CGF uses three resource tiers so hosts can enable governance features without paying the same cost everywhere.

## Layers

### minimal
- Use when you need the lowest resource footprint.
- Keep context selection, rule-based ranking, and compression on.
- Turn durable memory, TTL, eviction, and semantic relevance off.

### base
- Recommended default.
- Keep durable memory, TTL, eviction, rule-based ranking, and compression on.
- Keep semantic relevance off.
- This is usually the best trade-off for local Claw deployments.

### enhanced
- Use when long-running tasks and cross-session semantic recall matter.
- Keep base-layer capabilities on.
- Enable semantic relevance through a host adapter that provides embeddings and a similarity scorer.

## Resource profile

- `minimal`: lowest CPU, memory, disk, and latency cost.
- `base`: modest disk and I/O cost from durable memory, still no embedding cost.
- `enhanced`: highest cost due to embedding generation, vector similarity, and optional vector indexing.

## Recommended default

Use `base` by default. Add `enhanced` only for hosts or tasks that benefit from semantic memory and context retrieval.
