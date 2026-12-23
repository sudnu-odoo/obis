import pytest

from odoo_ai.app import updates

ASSETS = f"https://api.github.com/repos/{updates.REPOSITORY}/releases/assets"


def release(tag: str, names: list[str]) -> dict:
    return {
        "tag_name": tag,
        "body": "- Pick the database per session\n",
        "assets": [
            {
                "name": name,
                "url": f"{ASSETS}/{i}",
                "browser_download_url": f"https://github.com/x/releases/download/{tag}/{name}",
            }
            for i, name in enumerate(names, start=1)
        ],
    }


@pytest.fixture
def latest(monkeypatch):
    def publish(found: dict, current: str = "0.1.4") -> None:
        monkeypatch.setattr(updates, "_fetch", lambda path, token: found)
        monkeypatch.setattr(updates, "current_version", lambda: current)

    return publish


def test_compares_versions_as_numbers():
    assert updates.is_newer("0.1.10", "0.1.9")
    assert updates.is_newer("1.0.0", "0.9.9")
    assert not updates.is_newer("0.1.9", "0.1.9")
    assert not updates.is_newer("0.1.8", "0.1.9")


def test_a_newer_release_with_a_package_is_offered_with_its_notes(latest):
    latest(release("v0.2.0", ["odoo-ai-desktop_0.2.0_amd64.deb", "source.zip"]))
    found = updates.check("token")
    assert found is not None
    assert found.version == "0.2.0"
    assert found.notes == "- Pick the database per session"
    assert found.deb_url.endswith("odoo-ai-desktop_0.2.0_amd64.deb")
    assert found.model_dump(by_alias=True).keys() == {"version", "notes", "debUrl"}


def test_nothing_is_offered_when_up_to_date_or_without_a_package(latest):
    latest(release("v0.1.4", ["x_0.1.4_amd64.deb"]))
    assert updates.check("token") is None
    latest(release("v0.2.0", ["notes.txt"]))
    assert updates.check("token") is None


def test_nothing_is_checked_before_signing_in_to_github(latest):
    latest(release("v9.0.0", ["x_9.0.0_amd64.deb"]))
    assert updates.check(None) is None


def test_only_assets_of_this_repository_are_downloaded():
    assert updates.is_release_asset(f"{ASSETS}/123")
    for bad in [
        "https://api.github.com/repos/someone-else/odoo-ai-desktop/releases/assets/1",
        f"http://api.github.com/repos/{updates.REPOSITORY}/releases/assets/1",
        f"{ASSETS}/../../../x",
        f"{ASSETS}/",
    ]:
        assert not updates.is_release_asset(bad), bad
