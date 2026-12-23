"""First-run setup and Settings > Odoo versions: the Odoo engine, downloads, GitHub."""

from importlib import metadata
from pathlib import Path

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import command
from odoo_ai.runtime import doctor, system
from odoo_ai.runtime.github import DeviceCode
from odoo_ai.runtime.setup import GithubStatus, OdooVersions, PublishedVersions, SetupStatus
from odoo_ai.runtime.sources import Edition
from odoo_ai.runtime.support import AssistantLine


def _assistants(ctx: AppContext) -> list[AssistantLine]:
    return [
        AssistantLine(name=p.name, installed=p.installed, logged_in=p.logged_in)
        for p in ctx.assistants.statuses()
    ]


@command()
def setup_status(ctx: AppContext) -> SetupStatus:
    ai_ready = any(a.installed and a.logged_in for a in _assistants(ctx))
    return ctx.setup.status(ai_ready)


@command()
def use_found_sources(ctx: AppContext) -> list[str]:
    return ctx.setup.use_found_sources()


@command()
def use_source_folder(ctx: AppContext, path: Path) -> str:
    return ctx.runtime.use_source_at(path)


@command()
def github_status_cmd(ctx: AppContext) -> GithubStatus:
    return ctx.setup.github_status()


@command()
def install_tools(ctx: AppContext) -> None:
    ctx.setup.install_tools()


@command()
def repair_postgres(ctx: AppContext) -> None:
    ctx.setup.repair_postgres()


@command()
def forget_source(ctx: AppContext, version: str, edition: Edition) -> None:
    ctx.runtime.forget_source(version, edition)


@command()
def prepare_odoo(ctx: AppContext, version: str) -> None:
    ctx.setup.prepare_odoo(version)


@command()
def setup_report(ctx: AppContext) -> str:
    return ctx.setup.report(_assistants(ctx), metadata.version("odoo-ai-desktop"))


@command()
def download_odoo(ctx: AppContext, version: str, edition: Edition) -> None:
    ctx.setup.download_odoo(version, edition)


@command()
def github_connect(ctx: AppContext) -> DeviceCode:
    """Starts the sign-in and opens GitHub's page; the code is returned and also
    shown in the "github" setup task."""
    device = ctx.setup.github_connect()
    ctx.desktop.open_url(device.verification_uri)
    return device


@command()
def odoo_versions(ctx: AppContext) -> OdooVersions:
    return ctx.setup.odoo_versions()


@command()
def odoo_published_versions(ctx: AppContext) -> PublishedVersions:
    return ctx.setup.odoo_published_versions()


@command()
def remove_odoo_version(ctx: AppContext, version: str) -> None:
    ctx.runtime.remove_version(version)


@command()
def update_odoo_version(ctx: AppContext, version: str) -> None:
    ctx.runtime.update_if_stale(version, 0)


@command()
def use_odoo_folder(ctx: AppContext, version: str, edition: Edition, path: Path) -> None:
    ctx.runtime.use_folder(version, edition, path)


@command()
def check_environment(ctx: AppContext) -> doctor.Report:
    probe = doctor.Probe(
        odoo_sources=ctx.runtime.source_dirs(),
        assistants=[a.name for a in _assistants(ctx) if a.installed],
    )
    return doctor.check(system.report(system.probe(ctx.runtime.engine)), probe)
