from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


PROFILE_FILES = ('features.json', 'policy.json', 'approval.json', 'memory.json', 'context.json')


def load_governance_profile(profile_dir: str | Path) -> Dict[str, Any]:
    profile_path = Path(profile_dir)
    result: Dict[str, Any] = {'profile_path': str(profile_path)}
    for name in PROFILE_FILES:
        fp = profile_path / name
        if fp.exists():
            result[name.replace('.json', '')] = json.loads(fp.read_text(encoding='utf-8'))
    readme = profile_path / 'README.md'
    if readme.exists():
        result['readme'] = readme.read_text(encoding='utf-8')
    return result
