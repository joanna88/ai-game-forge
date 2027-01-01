"""Enforces the dependency direction described in ARCHITECTURE.md."""

import ast
from pathlib import Path

import aigameforge

PACKAGE = Path(aigameforge.__file__).parent
_BASE = {"core"}
_ENGINE = _BASE | {"games", "llm", "learning", "agents", "metrics", "live", "persistence"}
ALLOWED = {
    "core": set[str](),
    "games": _BASE,
    "llm": _BASE,
    "learning": _BASE | {"games", "llm"},
    "agents": _BASE | {"games", "llm", "learning"},
    "metrics": _BASE,
    "live": _BASE,
    "persistence": _BASE,
    "experiments": _ENGINE,
    "api": _ENGINE | {"experiments", "config", "composition"},
}


def _imported_modules(source: str) -> set[str]:
    """Return the names of `aigameforge.X` modules used in the code."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "use absolute imports"
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    parts = [name.split(".") for name in names]
    return {p[1] for p in parts if p[0] == "aigameforge" and len(p) > 1 and p[1] != "__version__"}


def test_import_scanner_finds_all_forms() -> None:
    source = (
        "import aigameforge.api.app\nfrom aigameforge.games import x\n"
        "from aigameforge import llm, __version__"
    )
    assert _imported_modules(source) == {"api", "games", "llm"}


def test_dependencies_point_in_one_direction() -> None:
    packages = {p.parent.name for p in PACKAGE.glob("*/__init__.py")}
    assert packages <= ALLOWED.keys(), "a new package needs an entry in ALLOWED and ARCHITECTURE.md"
    violations = [
        f"{path.relative_to(PACKAGE)} -> {sorted(extra)}"
        for package in packages
        for path in (PACKAGE / package).rglob("*.py")
        if (extra := _imported_modules(path.read_text()) - ALLOWED[package] - {package})
    ]
    assert violations == []
