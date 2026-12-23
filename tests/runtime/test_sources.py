import os
import threading
import time

import pytest
from conftest import community_files, enterprise_files, git, release_py

from odoo_ai.runtime import images
from odoo_ai.runtime.errors import GithubTimeout, NoAccess, OdooError
from odoo_ai.runtime.sources import (
    MISSING,
    Edition,
    SourceReady,
    clone_percent,
    refused,
    release_version,
)

WEEK = 7 * 24 * 3600


def test_update_stamps_keep_their_file_names():
    assert Edition.COMMUNITY.stamp_name() == ".updated-community"
    assert Edition.ENTERPRISE.stamp_name() == ".updated-enterprise"


def test_only_github_refusals_count_as_no_access():
    for log in [
        "git@github.com: Permission denied (publickey).\n"
        "fatal: Could not read from remote repository.",
        "remote: Repository not found.\nfatal: Authentication failed for 'https://github.com/odoo/enterprise.git/'",
        "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
    ]:
        assert refused(log), log
    for log in [
        "fatal: couldn't find remote ref refs/heads/16.5",
        "fatal: unable to access 'https://github.com/': Could not resolve host: github.com",
        "fatal: could not create leading directories of '/x/odoo': Permission denied",
    ]:
        assert not refused(log), log


def test_progress_covers_receiving_then_resolving():
    assert clone_percent("Receiving objects:  50% (5/10)") == 45
    assert clone_percent("Receiving objects: 100% (10/10), 4 MiB") == 90
    assert clone_percent("Resolving deltas: 100% (3/3), done.") == 100
    assert clone_percent("Cloning into 'x'...") is None


def test_reads_saas_versions_from_release_files():
    assert release_version(release_py("19.0")) == "19.0"
    assert release_version(release_py("saas-18.2")) == "saas-18.2"
    assert release_version("nothing here") is None


def test_community_and_enterprise_download_with_progress(env):
    rt = env.runtime
    seen = []
    rt.download_source("19.0", Edition.COMMUNITY, seen.append)
    assert seen[-1] == 100
    assert rt.source_state("19.0", Edition.COMMUNITY) == SourceReady(linked=False)
    rt.download_source("19.0", Edition.ENTERPRISE, lambda _: None)
    assert rt.enterprise_available("19.0")
    assert (rt.source_dir("19.0") / "odoo-bin").is_file()


def test_downloads_go_to_a_visible_folder_per_version(env):
    rt = env.runtime
    rt.download_source("17.0", Edition.COMMUNITY, lambda _: None)
    folder = env.dir / "odoo-versions" / "17.0" / "odoo"
    assert (folder / "odoo-bin").is_file()
    info = rt.downloaded_versions()[0]
    assert info.community_path == folder
    assert info.size_bytes > 0


def test_versions_share_one_repository_with_a_worktree_each(env):
    rt = env.runtime
    rt.ensure_source("17.0")
    rt.ensure_source("19.0")
    repos = list((rt.root / "sources" / "repos").iterdir())
    assert [r.name for r in repos] == ["odoo"]
    branches = git("-C", str(repos[0]), "branch", "--format=%(refname:short)").split()
    assert sorted(branches) == ["17.0", "19.0"]


def test_no_access_to_enterprise_is_told_apart_and_leaves_nothing_behind(env, tmp_path):
    rt = env.runtime_with(enterprise_git_url=str(tmp_path / "nowhere.git"))
    with pytest.raises(NoAccess):
        rt.download_source("19.0", Edition.ENTERPRISE, lambda _: None)
    assert rt.source_state("19.0", Edition.ENTERPRISE) == MISSING
    assert not rt.enterprise_available("19.0")


def test_rejects_versions_that_are_not_odoo_branches(env):
    for bad in ["master", "--upload-pack=x", "../19.0"]:
        with pytest.raises(OdooError):
            env.runtime.download_source(bad, Edition.COMMUNITY, lambda _: None)


def test_the_versions_on_github_are_listed_newest_first(env):
    assert env.runtime.available_versions() == ["20.0", "19.0", "saas-18.2", "18.0", "17.0", "16.0"]
    assert env.runtime.latest_saas() == "saas-18.2"


def test_the_published_versions_give_up_when_github_does_not_answer(env, tmp_path):
    slow = tmp_path / "bin"
    slow.mkdir()
    (slow / "git").write_text("#!/bin/sh\nsleep 5\n")
    (slow / "git").chmod(0o755)
    rt = env.runtime_with(network_timeout=0.3)
    path = os.environ["PATH"]
    os.environ["PATH"] = f"{slow}:{path}"
    try:
        started = time.monotonic()
        with pytest.raises(OdooError, match="did not answer"):
            rt.available_versions()
        assert time.monotonic() - started < 3
    finally:
        os.environ["PATH"] = path
    assert issubclass(GithubTimeout, OdooError)


def test_a_folder_the_user_already_has_is_used_after_checking_it(env, tmp_path):
    rt = env.runtime
    mine = tmp_path / "mine" / "odoo"
    community_files(mine, "18.0")
    with pytest.raises(OdooError, match=r"is Odoo 18\.0, not 19\.0"):
        rt.use_folder("19.0", Edition.COMMUNITY, mine)
    with pytest.raises(OdooError, match="no odoo-bin"):
        rt.use_folder("18.0", Edition.COMMUNITY, tmp_path)
    with pytest.raises(OdooError, match="no web_enterprise"):
        rt.use_folder("18.0", Edition.ENTERPRISE, tmp_path)
    rt.use_folder("18.0", Edition.COMMUNITY, mine)
    assert rt.source_state("18.0", Edition.COMMUNITY) == SourceReady(linked=True)
    assert rt.real_source_path("18.0", Edition.COMMUNITY) == mine


def test_a_chosen_folder_is_understood_whichever_level_is_picked(env, tmp_path):
    rt = env.runtime
    community_files(tmp_path / "w" / "odoo", "saas-18.2")
    enterprise_files(tmp_path / "w" / "enterprise", "saas-18.2")
    for picked in [tmp_path / "w", tmp_path / "w" / "odoo"]:
        found = rt.source_at(picked)
        assert found is not None
        assert found.version == "saas-18.2"
        assert found.enterprise == tmp_path / "w" / "enterprise"
    assert rt.source_at(tmp_path) is None
    assert rt.use_source_at(tmp_path / "w") == "saas-18.2"
    assert rt.enterprise_available("saas-18.2")
    with pytest.raises(OdooError, match="has no Odoo source"):
        rt.use_source_at(tmp_path / "w" / "enterprise")


def test_folders_on_the_computer_are_no_longer_searched(env, tmp_path):
    community_files(tmp_path / "odev" / "worktrees" / "19.0" / "odoo", "19.0")
    assert env.runtime.find_sources(tmp_path) == []
    assert env.runtime.use_found_sources(tmp_path) == []
    assert env.runtime.unused_sources(tmp_path) == []


def test_a_version_is_updated_after_a_week_but_not_while_it_runs(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    assert not rt.update_if_stale("19.0", WEEK)
    stamp = rt.root / "sources" / "19.0" / ".updated-community"
    stamp.write_text("0")
    env.engine.servers["specs_19_0_base_demo"] = (object(), 1)
    assert not rt.update_if_stale("19.0", WEEK)
    env.engine.servers.clear()
    assert rt.update_if_stale("19.0", WEEK)
    assert int(stamp.read_text()) > 0


def test_a_folder_the_user_linked_is_never_updated(env, tmp_path):
    rt = env.runtime
    mine = tmp_path / "mine"
    community_files(mine, "19.0")
    rt.use_folder("19.0", Edition.COMMUNITY, mine)
    assert not rt.update_if_stale("19.0", 0)


def test_stale_versions_are_updated_together(env):
    rt = env.runtime
    rt.ensure_source("17.0")
    rt.ensure_source("19.0")
    for version in ("17.0", "19.0"):
        (rt.root / "sources" / version / ".updated-community").write_text("0")
    assert rt.update_stale_versions(WEEK) == []
    assert all(v.updated > 0 for v in rt.downloaded_versions())


def test_removing_a_version_frees_its_files_but_keeps_linked_folders(env, tmp_path):
    rt = env.runtime
    rt.ensure_source("19.0")
    download = env.dir / "odoo-versions" / "19.0" / "odoo"
    rt.remove_version("19.0")
    assert not download.exists()
    assert rt.source_state("19.0", Edition.COMMUNITY) == MISSING
    mine = tmp_path / "mine"
    community_files(mine, "18.0")
    rt.use_folder("18.0", Edition.COMMUNITY, mine)
    rt.remove_version("18.0")
    assert (mine / "odoo-bin").is_file()
    assert rt.downloaded_versions() == []


def test_a_running_version_cannot_be_removed(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    env.engine.servers["specs_db_19_1"] = (object(), 1)
    with pytest.raises(OdooError, match="is running"):
        rt.remove_version("19.0")
    env.engine.servers.clear()


def test_a_linked_folder_that_was_moved_is_reported_and_can_be_forgotten(env, tmp_path):
    rt = env.runtime
    mine = tmp_path / "mine"
    community_files(mine, "19.0")
    rt.use_folder("19.0", Edition.COMMUNITY, mine)
    mine.rename(tmp_path / "moved")
    broken = rt.broken_sources()
    assert [(b.version, b.edition, b.path) for b in broken] == [("19.0", Edition.COMMUNITY, mine)]
    rt.forget_source("19.0", Edition.COMMUNITY)
    assert rt.broken_sources() == []


def test_ready_versions_are_newest_first(env):
    rt = env.runtime
    rt.ensure_source("17.0")
    rt.ensure_source("19.0")
    assert rt.ready_versions() == ["19.0", "17.0"]


def test_source_dirs_list_real_folders_for_the_assistant(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    rt.download_source("19.0", Edition.ENTERPRISE, lambda _: None)
    real = env.dir / "odoo-versions" / "19.0"
    assert rt.source_dirs() == [real / "enterprise", real / "odoo"]
    assert rt.source_dirs_for("19.0") == [real / "odoo", real / "enterprise"]
    assert rt.source_dirs_for("17.0") == []


def test_an_incomplete_enterprise_folder_is_neither_used_nor_read(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    (rt.root / "sources" / "19.0" / "enterprise").mkdir()
    assert not rt.enterprise_available("19.0")
    assert len(rt.source_dirs_for("19.0")) == 1


def test_community_is_downloaded_then_prepared_enterprise_only_downloaded(env):
    rt = env.runtime
    seen = []
    rt.download_and_prepare("20.0", Edition.COMMUNITY, seen.append)
    assert seen[-1] is None
    assert env.engine.built == [("odoo-ai-runtime:20.0-r2", {"VERSION": "20.0", "UBUNTU": "noble"})]
    assert env.engine.postgres
    assert rt.python_ready("20.0")
    rt.download_and_prepare("17.0", Edition.ENTERPRISE, seen.append)
    assert seen[-1] == 100
    assert rt.python_ready("17.0") and len(env.engine.built) == 1


def test_version_sizes_are_remembered_so_listing_stays_quick(env):
    rt = env.runtime
    rt.ensure_source("19.0")
    first = rt.downloaded_versions()[0].size_bytes
    (env.dir / "odoo-versions" / "19.0" / "odoo" / "big").write_bytes(b"x" * 10_000)
    assert rt.downloaded_versions()[0].size_bytes == first
    rt.forget_size("19.0")
    assert rt.downloaded_versions()[0].size_bytes == first + 10_000


def test_two_downloads_of_one_version_wait_for_each_other(env):
    rt = env.runtime
    errors = []

    def fetch():
        try:
            with rt.setup_lock("19.0"):
                rt.ensure_source("19.0")
        except OdooError as error:
            errors.append(error)

    threads = [threading.Thread(target=fetch) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert rt.ready_versions() == ["19.0"]


def test_the_published_engine_is_downloaded_when_there_is_one(env, monkeypatch):
    monkeypatch.setattr(images, "RUNTIME_IMAGE_REPOSITORY", "ghcr.io/odoo/odoo-ai-runtime")
    env.runtime.ensure_image("saas-19.2")
    assert env.engine.pulled == ["ghcr.io/odoo/odoo-ai-runtime:20.0-r2"]
    assert env.engine.built == []
    assert env.runtime.python_ready("20.0")


def test_the_engine_is_built_here_when_it_cannot_be_downloaded(env, monkeypatch):
    monkeypatch.setattr(images, "RUNTIME_IMAGE_REPOSITORY", "ghcr.io/odoo/odoo-ai-runtime")
    env.engine.unpublished = True
    env.runtime.ensure_image("18.0")
    assert env.engine.built == [("odoo-ai-runtime:18.0-r2", {"VERSION": "18.0", "UBUNTU": "noble"})]
