"""requirements.lock is what prod and CI install (docs/dependencies.md)."""

import re
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND = Path(__file__).resolve().parents[1]
# The Python on the Debian 12 app container, the oldest one the app must run on.
PROD_ENV = {"python_version": "3.11", "python_full_version": "3.11.2", "sys_platform": "linux"}


def _locked_for_prod() -> dict[str, str]:
    locked: dict[str, str] = {}
    for line in (BACKEND / "requirements.lock").read_text().splitlines():
        if not re.match(r"[A-Za-z0-9]", line):
            continue
        req = Requirement(line)
        if req.marker is None or req.marker.evaluate(PROD_ENV):
            locked[canonicalize_name(req.name)] = str(req.specifier).removeprefix("==")
    return locked


def test_lock_satisfies_every_declared_dependency() -> None:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]
    extras = project["optional-dependencies"]
    declared = project["dependencies"] + extras["dev"] + extras["bert"]
    locked = _locked_for_prod()
    stale = []
    for raw in declared:
        req = Requirement(raw)
        if req.url or (req.marker and not req.marker.evaluate(PROD_ENV)):
            continue
        version = locked.get(canonicalize_name(req.name))
        if version is None or not req.specifier.contains(version, prereleases=True):
            stale.append(f"{raw} (lock: {version})")
    assert not stale, "recompile requirements.lock: " + ", ".join(stale)


def test_update_scripts_install_from_the_lock() -> None:
    scripts = BACKEND.parent / "infra" / "scripts"
    for name in ("update-app.sh", "update-server.sh"):
        installs = [line for line in (scripts / name).read_text().splitlines() if "pip install" in line and "-e " in line]
        assert installs and all("-c requirements.lock" in line for line in installs), name
