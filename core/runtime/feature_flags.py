from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Iterable

LAYER_PRESETS: Dict[str, Dict[str, Any]] = {
    'minimal': {
        'memory': {
            'enabled': False,
            'backend': 'none',
            'ttl': False,
            'eviction': False,
        },
        'context': {
            'selection': True,
            'rule_ranking': True,
            'compression': True,
            'semantic_ranking': False,
        },
    },
    'base': {
        'memory': {
            'enabled': True,
            'backend': 'sqlite_or_jsonl',
            'ttl': True,
            'eviction': True,
        },
        'context': {
            'selection': True,
            'rule_ranking': True,
            'compression': True,
            'semantic_ranking': False,
        },
    },
    'enhanced': {
        'memory': {
            'enabled': True,
            'backend': 'sqlite_or_jsonl',
            'ttl': True,
            'eviction': True,
        },
        'context': {
            'selection': True,
            'rule_ranking': True,
            'compression': True,
            'semantic_ranking': True,
        },
        'semantic': {
            'enabled': True,
            'provider': 'adapter',
            'index': 'optional',
        },
    },
}

DEFAULT_PROFILE = {
    'layer': 'base',
    'notes': 'Base layer keeps durable memory lifecycle and rule-based context management on, while semantic retrieval remains opt-in.',
    'overrides': {},
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def resolve_feature_profile(profile: Dict[str, Any] | None = None) -> Dict[str, Any]:
    profile = profile or DEFAULT_PROFILE
    layer = profile.get('layer', 'base')
    if layer not in LAYER_PRESETS:
        raise ValueError(f'unknown feature layer: {layer}')
    resolved = _deep_merge(LAYER_PRESETS[layer], profile.get('overrides', {}))
    resolved['layer'] = layer
    resolved['notes'] = profile.get('notes', DEFAULT_PROFILE['notes'])
    return resolved


def feature_enabled(config: Dict[str, Any], path: Iterable[str], *, default: bool = False) -> bool:
    cursor: Any = config
    for segment in path:
        if not isinstance(cursor, dict) or segment not in cursor:
            return default
        cursor = cursor[segment]
    return bool(cursor)
