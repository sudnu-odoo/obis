from odoo_ai.app.registry import to_json
from odoo_ai.core.models import (
    Effort,
    Model,
    all_models,
    default_model,
    is_valid,
    models,
    provider_of,
    session_provider,
)
from odoo_ai.core.providers import Provider

CLAUDE, ANTIGRAVITY = Provider.CLAUDE, Provider.ANTIGRAVITY


def test_each_provider_lists_models_default_first():
    assert models(CLAUDE)[0].id == "sonnet"
    assert default_model(CLAUDE) == "sonnet"
    assert default_model(ANTIGRAVITY) == "gemini-3.8-flash-medium"


def test_the_models_claude_code_lists_replace_the_apps_own():
    listed = [Model(id="claude-opus-5-6", label="Opus 5.6", provider="Claude")]
    every = all_models(lambda _: True, listed)
    assert [m.label for m in every if m.provider == "Claude"] == ["Opus 5.6"]
    assert is_valid(CLAUDE, "claude-opus-5-6")
    assert default_model(CLAUDE) == "sonnet"


def test_all_models_lists_every_provider_and_locks_the_unavailable_ones():
    every = all_models(lambda p: p is CLAUDE, None)
    assert (every[0].id, every[0].locked) == ("sonnet", False)
    agy = [m for m in every if m.provider == "Antigravity"]
    assert len(agy) == 6
    assert all(m.locked for m in agy)
    assert len({m.id for m in every}) == len(every), "model ids must be unique across providers"


def test_only_known_effort_levels_are_kept():
    assert Effort.parse_lenient("high") is Effort.HIGH
    assert Effort.parse_lenient("turbo") is None


def test_the_chosen_model_decides_the_provider_even_mid_session():
    assert session_provider(CLAUDE, False, ANTIGRAVITY, CLAUDE) is ANTIGRAVITY
    assert session_provider(CLAUDE, True, ANTIGRAVITY, CLAUDE) is ANTIGRAVITY
    assert session_provider(ANTIGRAVITY, True, None, CLAUDE) is ANTIGRAVITY
    assert session_provider(ANTIGRAVITY, False, None, CLAUDE) is CLAUDE


def test_a_model_id_identifies_its_provider():
    assert provider_of("opus") is CLAUDE
    assert provider_of("gemini-3.8-flash-high") is ANTIGRAVITY
    assert provider_of("nonsense") is None
    assert provider_of("claude-opus-5-6") is CLAUDE
    assert provider_of("claude-x; rm -rf") is None
    assert provider_of("claude-sonnet-4-6") is ANTIGRAVITY


def test_models_carry_their_provider_and_start_unlocked():
    model = models(CLAUDE)[0]
    assert model.provider == "Claude"
    assert not model.locked
    assert to_json(model) == {
        "id": "sonnet",
        "label": "Sonnet 5.5",
        "provider": "Claude",
        "locked": False,
    }


def test_a_fixed_effort_and_a_needed_update_are_sent_only_when_set():
    agy = to_json(models(ANTIGRAVITY)[0])
    assert agy["effort"] == "medium"
    newer = Model(id="x", label="X", provider="Claude", needs_update=True)
    assert to_json(newer)["needsUpdate"] is True


def test_validity_is_scoped_to_the_provider():
    assert is_valid(CLAUDE, "opus")
    assert not is_valid(CLAUDE, "nonsense")
