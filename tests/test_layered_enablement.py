from core.runtime.feature_flags import resolve_feature_profile, feature_enabled


def test_base_layer_keeps_semantic_off_by_default():
    resolved = resolve_feature_profile({'layer': 'base', 'overrides': {}})
    assert feature_enabled(resolved, ['memory', 'enabled']) is True
    assert feature_enabled(resolved, ['memory', 'ttl']) is True
    assert feature_enabled(resolved, ['context', 'rule_ranking']) is True
    assert feature_enabled(resolved, ['context', 'semantic_ranking']) is False


def test_enhanced_layer_turns_semantic_on():
    resolved = resolve_feature_profile({'layer': 'enhanced', 'overrides': {}})
    assert feature_enabled(resolved, ['semantic', 'enabled']) is True
    assert feature_enabled(resolved, ['context', 'semantic_ranking']) is True


def test_overrides_can_disable_memory_even_on_base_layer():
    resolved = resolve_feature_profile({'layer': 'base', 'overrides': {'memory': {'enabled': False}}})
    assert feature_enabled(resolved, ['memory', 'enabled']) is False
