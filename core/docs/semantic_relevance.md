# Semantic Relevance Extension Points

CGF keeps semantic retrieval host-agnostic by defining interfaces instead of binding to any one embedding stack.

## Memory interfaces
- `core.memory.semantic_retrieval.EmbeddingProvider`
- `core.memory.semantic_retrieval.VectorSimilarityScorer`

## Context interfaces
- `core.context.semantic.EmbeddingProvider`
- `core.context.semantic.VectorSimilarityScorer`

Adapters can implement these with:
- local embeddings
- remote embeddings
- vector databases
- custom similarity functions

The placeholder providers intentionally raise `NotImplementedError`. This makes the extension point explicit without pretending a specific runtime dependency exists.
