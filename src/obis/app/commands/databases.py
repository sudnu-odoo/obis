"""Settings > Databases: the local Odoo databases and their servers."""

from obis.app.context import AppContext
from obis.app.registry import command
from obis.runtime.databases import DatabaseInfo, NewDatabase
from obis.runtime.models import CamelModel


class DatabaseForm(CamelModel):
    """What the "New database" form starts with for a version."""

    suggested_label: str
    enterprise_available: bool


@command()
def list_databases(ctx: AppContext) -> list[DatabaseInfo]:
    return ctx.runtime.list_databases()


@command()
def create_database(ctx: AppContext, database: NewDatabase) -> DatabaseInfo:
    return ctx.runtime.create_database(database)


@command()
def database_form(ctx: AppContext, version: str) -> DatabaseForm:
    return DatabaseForm(
        suggested_label=ctx.runtime.suggested_label(version),
        enterprise_available=ctx.runtime.enterprise_available(version),
    )


@command()
def rename_database(ctx: AppContext, name: str, label: str) -> None:
    ctx.runtime.rename_database(name, label)


@command()
def protect_database(ctx: AppContext, name: str, protected: bool) -> None:
    """Whether the AI, and the person, leave the database exactly as it is."""
    ctx.runtime.protect_database(name, protected)


@command()
def duplicate_database(ctx: AppContext, name: str, label: str) -> DatabaseInfo:
    return ctx.runtime.duplicate_database(name, label)


@command()
def reset_database(ctx: AppContext, name: str) -> None:
    ctx.runtime.reset_database(name)


@command()
def delete_database(ctx: AppContext, name: str) -> None:
    ctx.runtime.delete_database(name)


@command()
def start_database(ctx: AppContext, name: str) -> str:
    """Starts the database's Odoo if needed; returns the address to open."""
    return ctx.runtime.open_database(name)


@command()
def stop_database(ctx: AppContext, name: str) -> None:
    ctx.runtime.stop_database(name)
