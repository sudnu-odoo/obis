from pathlib import Path

from odoo_ai.runtime import doctor, system
from odoo_ai.runtime.docker_engine import EngineState
from odoo_ai.runtime.sources import BrokenSource, Edition, SourceMissing, SourceReady, VersionInfo
from odoo_ai.runtime.support import AssistantLine, SupportReport, redact
from odoo_ai.runtime.system import Fix, SystemProbe


def test_a_ready_machine_needs_nothing():
    report = system.report(SystemProbe())
    assert report.ready
    assert [r.key for r in report.requirements] == ["engine", "postgresql", "git", "pdf"]
    assert system.plan(SystemProbe()) == []


def test_a_stopped_engine_is_started_with_its_database_server():
    probe = SystemProbe(engine=EngineState.STOPPED, postgres_running=False)
    engine = system.report(probe).requirements[0]
    assert (engine.cause, engine.fix, engine.problem) == (
        "engineStopped",
        "automatic",
        "The Odoo engine isn't running.",
    )
    assert system.report(probe).requirements[1].ok, "nothing to say about the server yet"
    assert system.plan(probe) == [Fix.START_ENGINE, Fix.START_DATABASE_SERVER]


def test_a_stopped_database_server_needs_no_password():
    probe = SystemProbe(postgres_running=False)
    assert system.report(probe).requirements[1].cause == "postgresStopped"
    assert system.plan(probe) == [Fix.START_DATABASE_SERVER]


def test_what_the_app_cannot_fix_is_left_to_the_person_in_plain_words():
    for probe, cause in [
        (SystemProbe(engine=EngineState.MISSING), "engineMissing"),
        (SystemProbe(engine=EngineState.NO_ACCESS), "engineNoAccess"),
        (SystemProbe(git=False), "gitMissing"),
        (SystemProbe(pdf_tools=False), "pdfToolsMissing"),
    ]:
        problem = next(r for r in system.report(probe).requirements if not r.ok)
        assert (problem.cause, problem.fix) == (cause, "manual")
        assert system.plan(probe) == []
        for word in ("Docker", "Git", "SSH", "Python"):
            assert word not in problem.problem + problem.help + problem.label


def test_the_requirement_shape_matches_the_ui():
    shown = system.report(SystemProbe(git=False)).model_dump(by_alias=True)
    assert set(shown) == {"requirements", "ready"}
    assert set(shown["requirements"][2]) == {
        "key",
        "label",
        "ok",
        "problem",
        "cause",
        "help",
        "fix",
    }


def full() -> doctor.Probe:
    return doctor.Probe(
        odoo_sources=[Path("/rt/sources/18.0/odoo"), Path("/rt/sources/19.0/odoo")],
        assistants=["Claude Code", "Antigravity"],
    )


def get(report: doctor.Report, key: str) -> doctor.Check:
    return next(c for c in report.checks if c.key == key)


def test_a_full_setup_is_ready():
    report = doctor.check(system.report(SystemProbe()), full())
    assert report.is_ready()
    assert [c.key for c in report.checks] == [
        "engine",
        "postgresql",
        "git",
        "pdf",
        "odoo_source",
        "ai",
    ]
    assert all(c.status == "ok" and c.hint is None for c in report.checks)
    assert get(report, "odoo_source").detail == "18.0, 19.0"


def test_the_system_checks_say_what_the_setup_screen_says():
    sys_report = system.report(SystemProbe(engine=EngineState.STOPPED))
    report = doctor.check(sys_report, full())
    engine = get(report, "engine")
    assert engine.status == "missing" and engine.required
    assert engine.detail == sys_report.requirements[0].problem
    assert not report.is_ready()


def test_no_source_yet_is_only_a_warning_and_no_assistant_blocks():
    report = doctor.check(system.report(SystemProbe()), doctor.Probe(assistants=["Antigravity"]))
    assert get(report, "odoo_source").status == "warning"
    assert report.is_ready()
    none = doctor.check(system.report(SystemProbe()), doctor.Probe())
    assert get(none, "ai").status == "missing" and not none.is_ready()


def test_the_home_folder_and_a_long_enough_user_name_are_hidden():
    text = '/home/maria/odoo and /srv/maria/x and "maria" and mariachi'
    assert redact(text, Path("/home/maria"), "maria") == (
        '~/odoo and /srv/<user>/x and "<user>" and mariachi'
    )
    assert redact('/srv/al/x "al"', Path("/"), "al") == '/srv/al/x "al"'


def test_the_support_report_lists_everything_without_personal_paths():
    version = VersionInfo(
        version="19.0",
        community=SourceReady(linked=False),
        enterprise=SourceMissing(),
        updated=0,
        size_bytes=1,
        community_path=Path("/home/maria/odoo-versions/19.0/odoo"),
        enterprise_path=None,
        python_ready=True,
    )
    text = SupportReport(
        app_version="0.1.0",
        system=system.report(SystemProbe(pdf_tools=False)),
        versions=[version],
        broken=[
            BrokenSource(version="18.0", edition=Edition.ENTERPRISE, path=Path("/home/maria/ee"))
        ],
        assistants=[AssistantLine("Claude Code", True, False)],
        failed_steps=[("community:20.0", "Offline")],
        home=Path("/home/maria"),
        user="maria",
    ).render()
    assert "  FAIL  PDF tools: The PDF tools are not installed. (pdfToolsMissing)" in text
    assert "19.0  community ~/odoo-versions/19.0/odoo  enterprise -  engine ready" in text
    assert "MISSING 18.0 enterprise: ~/ee" in text
    assert "Claude Code: not logged in" in text
    assert "community:20.0: Offline" in text
    assert "/home/maria" not in text
