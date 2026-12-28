"""The Bubblewrap command line: an empty computer, plus exactly what is listed."""

import os
from dataclasses import dataclass, field
from pathlib import Path

SYSTEM_DIRS = ("/usr",)
SYSTEM_LINKS = ("/bin", "/sbin", "/lib", "/lib32", "/lib64")
SYSTEM_FILES = (
    "/etc/alternatives",
    "/etc/ca-certificates",
    "/etc/hosts",
    "/etc/ld.so.cache",
    "/etc/localtime",
    "/etc/nsswitch.conf",
    "/etc/passwd",
    "/etc/resolv.conf",
    "/etc/ssl",
    "/run/systemd/resolve",
)
"""Programs, certificates and name lookup. Nothing here holds a secret of the user."""

PASSED_VARIABLES = ("PATH", "HOME", "LANG", "LANGUAGE", "TERM", "TZ", "SSL_CERT_FILE")
PASSED_PREFIXES = ("LC_", "ANTHROPIC_")
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "NODE_EXTRA_CA_CERTS")


@dataclass
class Access:
    """What one sandboxed program may reach, besides the system itself."""

    cwd: Path
    read: list[Path] = field(default_factory=list)
    write: list[Path] = field(default_factory=list)
    mounted: list[tuple[Path, Path]] = field(default_factory=list)
    """Writable folders or files shown at another place: (on this computer, inside)."""


def command(program: Path, access: Access, argv: list[str]) -> list[str]:
    a = [str(program), "--die-with-parent", "--new-session"]
    a += ["--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts"]
    a += ["--unshare-net"]
    a += ["--unshare-cgroup-try", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    a += ["--tmpfs", str(Path.home())]
    for folder in SYSTEM_DIRS:
        a += ["--ro-bind", folder, folder]
    for name in SYSTEM_LINKS:
        if os.path.islink(name):
            a += ["--symlink", os.readlink(name), name]
        elif os.path.isdir(name):
            a += ["--ro-bind", name, name]
    for name in SYSTEM_FILES:
        a += ["--ro-bind-try", name, name]
    # Writable after read-only: a file to change may sit inside a folder only read.
    for path in access.read:
        a += ["--ro-bind-try", str(path), str(path)]
    for path in access.write:
        a += ["--bind", str(path), str(path)]
    for source, inside in access.mounted:
        a += ["--bind", str(source), str(inside)]
    a += ["--chdir", str(access.cwd), "--", *argv]
    return a


def environment(variables: dict[str, str]) -> dict[str, str]:
    """Only what a program needs to run and to reach its AI service: no other keys."""
    return {
        name: value
        for name, value in variables.items()
        if name in PASSED_VARIABLES
        or name.startswith(PASSED_PREFIXES)
        or name.upper() in PROXY_VARIABLES
    }
