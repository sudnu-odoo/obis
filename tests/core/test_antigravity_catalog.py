from obis.core.antigravity import AntigravityAdapter, catalog
from obis.core.antigravity.catalog import parse
from obis.core.assistant import TurnSpec
from obis.core.models import Effort, all_models, provider_of
from obis.core.providers import Provider


def test_installed_models_replace_stale_names_and_keep_their_efforts():
    listed = parse("Fetching models...\ngemini-helium-low\tGemini Helium (Low)\n")
    assert listed and listed[0].effort is Effort.LOW
    assert provider_of(listed[0].id) is Provider.ANTIGRAVITY
    models = all_models(lambda _: True, None, {Provider.ANTIGRAVITY: listed})
    assert [m.id for m in models if m.provider == "Antigravity"] == ["gemini-helium-low"]
    assert parse("No models available") is None


def test_an_unchosen_model_uses_the_installed_catalog(tmp_path, monkeypatch):
    listed = parse("gemini-helium-high\tHelium High\ngemini-helium-medium\tHelium Medium\n")
    monkeypatch.setattr(catalog, "list_models", lambda _: listed)
    spec = TurnSpec(prompt="hi", session_id="s", resume=False, program=tmp_path / "agy")
    invocation = AntigravityAdapter().invocation(spec, tmp_path)
    assert "gemini-helium-medium" in invocation.args
