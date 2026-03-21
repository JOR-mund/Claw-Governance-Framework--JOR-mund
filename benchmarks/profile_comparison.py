from __future__ import annotations

from pathlib import Path

from core.runtime.governance_profiles import load_governance_profile


def compare_profiles(root: str | Path, names: list[str]) -> dict[str, dict[str, object]]:
    root = Path(root)
    out = {}
    for name in names:
        profile = load_governance_profile(root / name)
        out[name] = {
            'layer': profile.get('features', {}).get('layer'),
            'semantic': profile.get('context', {}).get('semantic'),
            'memory_retention_days': profile.get('memory', {}).get('default_ttl_days'),
        }
    return out


if __name__ == '__main__':
    print(compare_profiles(Path(__file__).resolve().parents[1] / 'profiles', ['safe-local-assistant', 'ops-agent']))
