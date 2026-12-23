"""What every command can reach: one object per area, each owning its own state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from odoo_ai.app.desktop import Desktop
    from odoo_ai.app.events import EventBus
    from odoo_ai.core.assistants import Assistants
    from odoo_ai.core.settings import SettingsStore
    from odoo_ai.core.workspace import Workspace
    from odoo_ai.runtime.runtime import Runtime
    from odoo_ai.runtime.setup import Setup


@dataclass
class AppContext:
    workspace: Workspace
    settings: SettingsStore
    runtime: Runtime
    setup: Setup
    assistants: Assistants
    bus: EventBus
    desktop: Desktop
