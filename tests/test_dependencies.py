"""Every third-party module the app imports must be installable from requirements.txt alone.

Guards against a module that is present locally only through dev/test tooling
(e.g. httpx via the FastAPI TestClient) but missing in production.
"""

from __future__ import annotations

import ast
import sys
from importlib.metadata import PackageNotFoundError, packages_distributions, requires
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIRST_PARTY = {"app"}
OPTIONAL = {"google.cloud"}  # Firestore: optional, imported lazily with a safe fallback


def _imports() -> set[str]:
    found: set[str] = set()
    for path in (ROOT / "app").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.add(node.module)
    return found


def _declared() -> set[str]:
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return {
        line.split("==")[0].strip().lower()
        for line in lines
        if line.strip() and not line.startswith("#")
    }


def _closure(names: set[str]) -> set[str]:
    """Declared distributions plus everything they transitively require."""
    seen: set[str] = set()
    stack = list(names)
    while stack:
        name = stack.pop().lower().replace("_", "-")
        if name in seen:
            continue
        seen.add(name)
        try:
            reqs = requires(name) or []
        except PackageNotFoundError:
            continue
        stack.extend(
            r.split(";")[0]
            .split("[")[0]
            .split("<")[0]
            .split(">")[0]
            .split("=")[0]
            .split("~")[0]
            .split("!")[0]
            .strip()
            for r in reqs
            if "extra ==" not in r
        )
    return seen


def test_runtime_imports_are_declared_dependencies():
    """Runtime imports are declared dependencies."""
    available = _closure(_declared())
    dist_map = packages_distributions()
    missing = []
    for module in sorted(_imports()):
        top = module.split(".")[0]
        if top in FIRST_PARTY or top in sys.stdlib_module_names or top == "__future__":
            continue
        if any(module == o or module.startswith(o + ".") for o in OPTIONAL):
            continue
        dists = {d.lower().replace("_", "-") for d in dist_map.get(top, [])}
        if not dists & available:
            missing.append(f"{module} (from {sorted(dists) or 'unknown'})")
    assert not missing, f"imported but not installed by requirements.txt: {missing}"


@pytest.mark.parametrize("module", ["httpx"])
def test_dev_only_modules_are_not_imported_by_the_app(module):
    """Dev only modules are not imported by the app."""
    assert module not in {m.split(".")[0] for m in _imports()}
