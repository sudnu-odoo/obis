"""Settings persistence against a temporary file."""

import json
from pathlib import Path

import pytest

from obis.core.providers import Provider
from obis.core.settings import Settings, SettingsStore


@pytest.fixture
def store(tmp_path: Path) -> SettingsStore:
    return SettingsStore(tmp_path / "cfg" / "settings.json")


def test_defaults_before_anything_is_saved(store: SettingsStore):
    s = store.load()
    assert s == Settings()
    assert (s.provider, s.default_version, s.demo_data) == (Provider.CLAUDE, "20.0", True)


def test_saved_settings_round_trip_and_create_the_folder(store: SettingsStore):
    settings = Settings(provider=Provider.CLAUDE, default_version="18.0", demo_data=False)
    store.save(settings)
    assert store.path.is_file()
    assert store.load() == settings


def test_the_file_uses_camel_case_names(store: SettingsStore):
    store.save(Settings())
    saved = json.loads(store.path.read_text())
    assert saved == {
        "provider": "claude",
        "defaultVersion": "20.0",
        "demoData": True,
        "autoUpdateCheck": True,
    }


def test_unknown_fields_are_ignored_and_missing_ones_default(store: SettingsStore):
    store.path.parent.mkdir(parents=True)
    store.path.write_text('{"defaultVersion":"17.0","future":"value"}')
    s = store.load()
    assert (s.default_version, s.provider, s.demo_data) == ("17.0", Provider.CLAUDE, True)


def test_a_corrupt_file_falls_back_to_defaults_and_is_kept_aside(store: SettingsStore):
    store.path.parent.mkdir(parents=True)
    store.path.write_text("not json")
    assert store.load() == Settings()
    store.save(Settings())
    aside = store.path.with_suffix(".json.bad")
    assert aside.read_text() == "not json", "saving does not lose it"
