"""What every command can reach: one object per area, each owning its own state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from obis.app.desktop import Desktop
    from obis.app.events import EventBus
    from obis.core.assistants import Assistants
    from obis.core.settings import SettingsStore
    from obis.core.workspace import Workspace
    from obis.runtime.runtime import Runtime
    from obis.runtime.setup import Setup


@dataclass
class AppContext:
    workspace: Workspace
    settings: SettingsStore
    runtime: Runtime
    setup: Setup
    assistants: Assistants
    bus: EventBus
    desktop: Desktop
