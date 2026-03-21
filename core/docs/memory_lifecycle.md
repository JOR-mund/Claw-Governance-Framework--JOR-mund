# Memory Lifecycle

CGF memory lifecycle management separates **write eligibility**, **time-based expiration**, and **capacity eviction**.

## TTL
- `episodic`: defaults to 14 days
- `inference`: defaults to 7 days
- `project` / `task`: defaults to 30 days
- `user`: no default expiration

A record can override defaults with `metadata.ttl_days`.

## Eviction
When a persistent store reaches `max_records`, CGF keeps higher-value memories and evicts lower-value ones.
The score favors:
- higher confidence
- durable memory types (`user`, `project`)
- richer tagging
- more recent access

Expired memories are evicted first.
