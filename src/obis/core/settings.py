"""User settings, stored as one small JSON file. Unknown or missing fields fall
back to defaults, so an older or hand-edited file never breaks the app."""

import contextlib
import json
import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from obis.core.fsutil import write_atomic
from obis.core.providers import Provider

_log = logging.getLogger(__name__)


class Settings(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    provider: Provider = Provider.CLAUDE
    """AI assistant used for new sessions."""
    default_version: str = "20.0"
    """Odoo version used for screenshots when the user does not name one."""
    demo_data: bool = True
    """Create screenshot databases with Odoo demo data (realistic records)."""
    auto_update_check: bool = True
    """Look for a new version of the app at start, then once a day."""


class SettingsStore:
    """The settings file."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> Settings:
        """The settings, or the defaults when the file is missing or unreadable.
        A file that cannot be parsed is moved to `settings.json.bad` first, so the
        next save does not destroy what the person had."""
        try:
            raw = self._path.read_text()
        except (OSError, UnicodeDecodeError):
            return Settings()
        try:
            return Settings.model_validate(json.loads(raw))
        except ValueError as error:
            aside = self._path.with_suffix(".json.bad")
            _log.warning("settings: %s is not valid (%s); moved to %s", self._path, error, aside)
            with contextlib.suppress(OSError):
                self._path.replace(aside)
            return Settings()

    def save(self, settings: Settings) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self._path, settings.model_dump_json(by_alias=True, indent=2))
