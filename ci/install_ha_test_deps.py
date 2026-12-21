#!/usr/bin/env python3
"""Install the test environment against the LATEST stable Home Assistant, pinned.

Usage (inside the test venv): python ci/install_ha_test_deps.py [requirements_test.txt]

Every CI run resolves the version anew, so the tests never sit on an old Home Assistant:
1. V = newest stable `homeassistant` on PyPI for which core's test harness
   `pytest-homeassistant` is published with the same version (it is released together with
   HA; if it lags a few hours, the newest version both have is used).
2. The requirements file is flattened (following `-r` includes) into a temporary file with
   every `homeassistant` pin removed: upstream pins an older HA in requirements_dev.txt,
   which cannot be installed next to pytest-homeassistant==V. Upstream's files are not
   touched, so syncs from upstream never conflict on this.
3. pip install pytest-homeassistant==V plus that file, constrained by core's
   homeassistant/package_constraints.txt at tag V. That pins every package HA pins
   (e.g. habluetooth), so a third-party release cannot drift away from what V ships with
   (habluetooth 10.0.0 broke every bluetooth fixture on 2026-12-20). Except UNPIN:
   pins with no Python 3.14 wheel on PyPI (HA builds them itself).
4. Prints V and writes it to .ha-test-version for the build log.

HA_VERSION=<v> in the environment forces a version (e.g. to reproduce an old run).
Stdlib only: runs in a bare python:3.14-slim image (no curl there).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

PYPI = "https://pypi.org/pypi/{name}/json"
CONSTRAINTS = (
    "https://raw.githubusercontent.com/home-assistant/core/{v}/homeassistant/package_constraints.txt"
)
STABLE = re.compile(r"^\d+\.\d+\.\d+$")
# Pins dropped from core's constraints: HA builds these on its own wheel server, PyPI has
# no wheel for the pinned version on Python 3.14 and the slim image has no compiler.
# Their newer releases ship abi3 wheels. Only used by assist-pipeline imports in tests.
UNPIN = {"pymicro-vad", "pyspeex-noise"}
HA_PIN = re.compile(r"^homeassistant\s*([=<>!~]|$)", re.IGNORECASE)


def _releases(name: str) -> set[str]:
    with urllib.request.urlopen(PYPI.format(name=name), timeout=60) as resp:  # noqa: S310
        data = json.load(resp)
    return {v for v, files in data["releases"].items() if files and STABLE.match(v)}


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split("."))


def resolve() -> str:
    forced = os.environ.get("HA_VERSION", "").strip()
    if forced:
        return forced
    both = _releases("homeassistant") & _releases("pytest-homeassistant")
    if not both:
        sys.exit("no Home Assistant version with a published pytest-homeassistant")
    return max(both, key=_key)


def constraints(version: str) -> str:
    """Download core's constraints for version, minus UNPIN, into a temp file."""
    with urllib.request.urlopen(CONSTRAINTS.format(v=version), timeout=60) as resp:  # noqa: S310
        text = resp.read().decode()
    kept = []
    for line in text.splitlines():
        name = re.split(r"[=<>!~;\[ ]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")
        if name in UNPIN:
            print(f"    not constraining: {line.strip()}")
            continue
        kept.append(line)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tmp:
        tmp.write("\n".join(kept) + "\n")
    return tmp.name


def flatten(req: Path, seen: set[Path] | None = None) -> list[str]:
    """Return the requirement lines of req and its -r includes, minus homeassistant pins."""
    seen = seen if seen is not None else set()
    req = req.resolve()
    if req in seen:
        return []
    seen.add(req)
    lines: list[str] = []
    for raw in req.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith(("-r ", "--requirement ")):
            lines += flatten(req.parent / line.split(None, 1)[1], seen)
        elif HA_PIN.match(line):
            print(f"    dropping upstream pin: {line}")
        else:
            lines.append(line)
    return lines


def main() -> None:
    req = Path(sys.argv[1] if len(sys.argv) > 1 else "requirements_test.txt")
    version = resolve()
    print(f"=== testing against Home Assistant {version} (latest stable with pytest-homeassistant) ===")
    Path(".ha-test-version").write_text(version + "\n")
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tmp:
        tmp.write("\n".join(flatten(req)) + "\n")
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q",
         "-c", constraints(version),
         f"pytest-homeassistant=={version}", "-r", tmp.name],
        check=True,
    )


if __name__ == "__main__":
    main()
