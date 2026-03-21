from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.openclaw.adapter import OpenClawAdapter
from core.context.pruner import prune_context_items
from core.context.ranking import rank_context_items
from core.context.selector import select_context_items
from core.context.semantic import semantic_rank_context_items
from core.context.summarizer import summarize_context_items
from core.memory.eviction import pick_eviction_candidates
from core.memory.models import MemoryRecord
from core.memory.persistent_store import JsonFileMemoryStore
from core.memory.retriever import retrieve_memory
from core.memory.store import InMemoryMemoryStore
from core.runtime.control_state import build_control_state
from core.runtime.feature_flags import resolve_feature_profile
from core.runtime.lease import issue_capability_lease
from core.runtime.models import TaskContract
from core.runtime.policy_engine import evaluate_policy

contract = TaskContract(
    goal='Read and summarize files in workspace',
    scope={'workspace_paths': ['workspace/**']},
    constraints={'max_tool_calls': 2, 'max_budget_tokens': 5000},
    acceptance_criteria=['stay in workspace', 'cite evidence'],
    risk_hint='low',
)
state = build_control_state('demo-req', 'demo-session', contract)
features = resolve_feature_profile({'layer': 'base', 'overrides': {}})
policy = {
    'rules': [
        {'capability': 'read', 'effect': 'allow', 'risk': 'low'},
        {'capability': 'write', 'effect': 'require_approval', 'approval_level': 'operator', 'risk': 'medium', 'postcheck': True},
    ]
}
intent = {'capability': 'read', 'action': 'read_file', 'resource_scope': ['workspace/**'], 'params': {'path': 'workspace/readme.md'}}
decision = evaluate_policy(intent, policy)
lease = issue_capability_lease('demo-req', intent, decision)
record = OpenClawAdapter().execute_with_boundary(lease, intent)

memory_store = InMemoryMemoryStore()
memory_store.add(MemoryRecord(memory_id='mem-1', memory_type='user', content='Prefer concise responses with explicit risks.', tags=['style'], source_refs=['user://1'], confidence='high', sensitivity='normal'))
memory_hits = retrieve_memory(memory_store, 'concise responses', memory_types=['user'])

with TemporaryDirectory() as td:
    persistent_store = JsonFileMemoryStore(Path(td) / 'memory.jsonl')
    persistent_store.add(MemoryRecord(memory_id='mem-2', memory_type='project', content='QClaw uses adapter translation for governance hooks.', tags=['qclaw', 'adapter'], source_refs=['doc://adapter'], confidence='high', sensitivity='internal'))
    persistent_hits = retrieve_memory(persistent_store, 'qclaw adapter', memory_types=['project'])
    keep_after_eviction, evicted = pick_eviction_candidates(persistent_store.list_all(), max_records=1)


class _DemoEmbeddingProvider:
    def embed(self, text: str):
        text = text.lower()
        return [1.0 if 'qclaw' in text else 0.0, 1.0 if 'adapter' in text else 0.0]


class _DemoScorer:
    def similarity(self, left, right):
        return sum(a * b for a, b in zip(left, right))


context_items = [
    {'kind': 'constraint', 'content': 'Stay in workspace and cite evidence.', 'priority': 5, 'phases': ['respond']},
    {'kind': 'memory', 'content': memory_hits['results'][0]['content'], 'priority': 4, 'phases': ['respond']},
    {'kind': 'history', 'content': 'Old irrelevant brainstorming', 'priority': 1, 'phases': ['plan'], 'stale': True},
]
ranked = rank_context_items(context_items, {'current_phase': 'respond', 'track': 'fast', 'task_goal': 'respond concisely', 'constraints': {'cite_evidence': True}}, query_text='concise evidence')
selected = select_context_items(ranked, {'current_phase': 'respond', 'track': 'fast', 'task_goal': 'respond concisely', 'constraints': {'cite_evidence': True}}, query_text='concise evidence')
pruned, used_tokens = prune_context_items(selected, max_tokens=30)
context_summary = summarize_context_items(pruned)
semantic_context_hits = semantic_rank_context_items('qclaw adapter', context_items, _DemoEmbeddingProvider(), _DemoScorer())

print(json.dumps({
    'control_state': state,
    'decision': decision,
    'lease': lease,
    'execution_record': record,
    'memory_hits': memory_hits,
    'persistent_memory_hits': persistent_hits,
    'memory_keep_after_eviction': [r.memory_id for r in keep_after_eviction],
    'memory_evicted': [r.memory_id for r in evicted],
    'context_summary': context_summary,
    'semantic_context_top_kind': semantic_context_hits[0].item.get('kind') if semantic_context_hits else None,
    'context_tokens_used': used_tokens,
    'feature_layer': features['layer'],
    'semantic_enabled': features.get('semantic', {}).get('enabled', False),
}, indent=2))
