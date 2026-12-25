"""A fresh database starts from a ready copy with the closest apps."""

import json

from obis.runtime.databases import NewDatabase
from obis.runtime.ready_copies import CATALOG, KEPT_PER_VERSION, MAX_AGE_MS


def make(env, *modules: str, demo_data: bool = True) -> str:
    return env.runtime.create_database(
        NewDatabase(label="Demo", version="19.0", modules=list(modules), demo_data=demo_data)
    ).name


def installed_since(env, count: int) -> list[str]:
    commands = [j.command for j in env.engine.jobs[count:] if "-i" in j.command]
    return [c[c.index("-i") + 1] for c in commands]


def ready(env) -> list[str]:
    return [name for name in env.engine.dbs if name.startswith("obis_ready_")]


def test_the_same_apps_again_are_copied_with_their_files_and_nothing_is_installed(env):
    first = make(env, "sale", "stock")
    for name in ready(env):
        folder = env.runtime.filestore(name) / "ab"
        folder.mkdir(parents=True)
        (folder / "logo").write_text("x")
    count = len(env.engine.jobs)
    second = make(env, "stock", "sale")
    assert installed_since(env, count) == []
    assert env.engine.dbs[second].modules == env.engine.dbs[first].modules
    assert (env.runtime.filestore(second) / "ab" / "logo").read_text() == "x"


def test_only_the_apps_the_closest_copy_lacks_are_installed(env):
    make(env, "sale")
    count = len(env.engine.jobs)
    make(env, "sale", "stock")
    assert installed_since(env, count) == ["stock"]


def test_a_copy_never_brings_an_app_nobody_asked_for(env):
    make(env, "sale", "stock")
    assert env.engine.dbs[make(env, "sale")].modules == {"base", "sale"}


def test_changes_people_make_never_reach_the_next_database(env):
    first = make(env, "sale")
    env.runtime.install_missing(first, ["stock"])
    assert env.engine.dbs[make(env, "sale")].modules == {"base", "sale"}


def test_demo_data_is_never_mixed(env):
    make(env, "sale", demo_data=True)
    count = len(env.engine.jobs)
    make(env, "sale", demo_data=False)
    assert installed_since(env, count) == ["base", "sale"]


def test_ready_copies_are_not_among_the_persons_databases(env):
    name = make(env, "sale")
    assert ready(env)
    assert env.runtime.databases() == [name]
    assert [d.name for d in env.runtime.list_databases()] == [name]


def test_an_old_copy_is_replaced(env):
    make(env, "sale")
    path = env.runtime.state_dir() / CATALOG
    stored = json.loads(path.read_text())
    for copy in stored.values():
        copy["created_at"] -= MAX_AGE_MS + 1000
    path.write_text(json.dumps(stored))
    count = len(env.engine.jobs)
    make(env, "sale")
    assert installed_since(env, count) == ["base", "sale"]


def test_a_copy_that_disappeared_is_made_again(env):
    make(env, "sale")
    for name in ready(env):
        del env.engine.dbs[name]
    count = len(env.engine.jobs)
    make(env, "sale")
    assert installed_since(env, count) == ["base", "sale"]


def test_only_the_last_used_copies_are_kept(env):
    for i in range(KEPT_PER_VERSION + 2):
        make(env, f"app{i}")
    assert len(ready(env)) == KEPT_PER_VERSION + 1  # and the one without apps
    count = len(env.engine.jobs)
    make(env, "app0")
    assert installed_since(env, count) == ["app0"]


def test_removing_a_version_removes_its_copies(env):
    name = make(env, "sale")
    env.runtime.remove_version("19.0")
    assert ready(env) == []
    assert name in env.runtime.databases()
