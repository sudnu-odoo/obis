"""Removes the parts of Qt the app never loads, which are most of its size.

Kept: the Qt modules the window uses, every library they link to (followed with
ldd), the plugins a desktop window needs and the English browser locale.

Usage: prune_qt.py <site-packages dir>
"""

import shutil
import subprocess
import sys
from pathlib import Path

USED_MODULES = [
    "QtCore",
    "QtGui",
    "QtWidgets",
    "QtNetwork",
    "QtWebChannel",
    "QtWebEngineCore",
    "QtWebEngineWidgets",
    "QtPrintSupport",
    "sip",
]
USED_PLUGINS = {
    "platforms",
    "platformthemes",
    "platforminputcontexts",
    "imageformats",
    "iconengines",
    "xcbglintegrations",
    "egldeviceintegrations",
    "tls",
    "networkinformation",
    "generic",
    "wayland-decoration-client",
    "wayland-graphics-integration-client",
    "wayland-shell-integration",
}
KEPT_LOCALES = {"en-US.pak"}


def main(site_packages: Path) -> None:
    pyqt = site_packages.resolve() / "PyQt6"
    qt = pyqt / "Qt6"
    _keep_only(qt / "plugins", USED_PLUGINS)
    shutil.rmtree(qt / "qml", ignore_errors=True)
    _prune_translations(qt / "translations")
    bindings = [p for p in pyqt.glob("*.so") if p.name.split(".")[0] in USED_MODULES]
    for unused in set(pyqt.glob("*.so")) - set(bindings):
        unused.unlink()
    for stub in pyqt.glob("*.pyi"):
        stub.unlink()
    needed = _linked_libraries(
        [*bindings, *(qt / "plugins").rglob("*.so"), *(qt / "libexec").glob("*")], qt / "lib"
    )
    for library in (qt / "lib").iterdir():
        if library.is_file() and library.name not in needed:
            library.unlink()


def _keep_only(folder: Path, names: set[str]) -> None:
    for entry in folder.iterdir():
        if entry.name not in names:
            shutil.rmtree(entry)


def _prune_translations(folder: Path) -> None:
    for entry in folder.iterdir():
        if entry.is_file():
            entry.unlink()
    for locale in (folder / "qtwebengine_locales").iterdir():
        if locale.name not in KEPT_LOCALES:
            locale.unlink()


def _linked_libraries(roots: list[Path], lib_dir: Path) -> set[str]:
    needed: set[str] = set()
    pending = [r for r in roots if r.is_file()]
    while pending:
        for line in _ldd(pending.pop(), lib_dir):
            if line.startswith(str(lib_dir)):
                library = Path(line)
                if library.name not in needed:
                    needed.add(library.name)
                    pending.append(library)
    return needed


def _ldd(binary: Path, lib_dir: Path) -> list[str]:
    output = subprocess.run(
        ["ldd", str(binary)],
        capture_output=True,
        text=True,
        env={"LD_LIBRARY_PATH": str(lib_dir)},
        check=False,
    ).stdout
    return [part.split(" (")[0].strip() for part in output.split("=> ")[1:]]


if __name__ == "__main__":
    main(Path(sys.argv[1]))
