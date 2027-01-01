"""Check the consistency of project documentation. Uses only the standard library."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_FILES = [
    "LICENSE",
    "README.md",
    "ARCHITECTURE.md",
    "TECHNICAL_DECISIONS.md",
    "TESTING.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "docs/TUTORIAL.md",
    "docs/USER_GUIDE.md",
    "docs/KAGGLE.md",
    "docs/agents/README.md",
    "docs/games/README.md",
    "examples/README.md",
]
MODULES = [
    "Game Engine",
    "Agent Engine",
    "LLM Provider",
    "Learning Engine",
    "Experiment Manager",
    "Metrics Engine",
    "Visualization Engine",
    "API Layer",
    "Persistence Layer",
]
SKIPPED_DIRS = {"node_modules", ".venv", "data", ".git", "dist"}
TEXT_FILES = {
    ".md",
    ".py",
    ".ts",
    ".tsx",
    ".css",
    ".html",
    ".toml",
    ".js",
    ".example",
    ".ipynb",
    ".yaml",
}
POLISH_LETTERS = re.compile("[\u0105\u0107\u0119\u0142\u0144\u015b\u017a\u017c]", re.IGNORECASE)


def read(name: str) -> str:
    """Return the content of a project file, or empty text when it is missing.

    Args:
        name: Path from the root of the project.

    Returns:
        The text of the file.
    """
    path = ROOT / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def strip_code(text: str) -> str:
    """Remove code blocks so that they are not taken for headings and links.

    Args:
        text: Text in Markdown.

    Returns:
        The text without the blocks.
    """
    return re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)


def anchors(text: str) -> set[str]:
    """Return heading anchors in the format used by GitHub.

    Args:
        text: Text in Markdown.

    Returns:
        Anchors without the `#` sign.
    """
    headings = re.findall(r"^#+ (.+)$", strip_code(text), flags=re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}


def check_files() -> list[str]:
    """Check that required files exist and are not empty.

    Returns:
        Descriptions of the problems found.
    """
    return [f"missing or empty file: {n}" for n in REQUIRED_FILES if not read(n).strip()]


def check_links() -> list[str]:
    """Check local links and anchors in all Markdown files.

    Returns:
        Descriptions of the problems found.
    """
    errors = []
    for path in ROOT.rglob("*.md"):
        relative = path.relative_to(ROOT)
        if SKIPPED_DIRS & set(relative.parts):
            continue
        for link in re.findall(r"\]\(([^)\s]+)\)", strip_code(path.read_text(encoding="utf-8"))):
            if re.match(r"[a-z]+:", link):
                continue
            name, _, anchor = link.partition("#")
            target = (path.parent / name).resolve() if name else path
            if not target.exists():
                errors.append(f"{relative}: broken link {link}")
            elif anchor and anchor not in anchors(target.read_text(encoding="utf-8")):
                errors.append(f"{relative}: no heading for {link}")
    return errors


def check_architecture() -> list[str]:
    """Check that all modules are listed and allowed imports have no cycles.

    Returns:
        Descriptions of the problems found.
    """
    text = read("ARCHITECTURE.md")
    errors = [f"module missing from the table: {m}" for m in MODULES if f"| {m} |" not in text]
    seen: set[str] = set()
    for package, allowed in re.findall(
        r"^\| [^|]+ \| `(\w+)` \| [^|]+ \| ([^|]+) \|$", text, flags=re.M
    ):
        unknown = set(re.findall(r"`(\w+)`", allowed)) - seen
        if unknown:
            errors.append(f"{package}: depends on a later module {sorted(unknown)}")
        seen.add(package)
    if len(seen) != len(MODULES) + 1:
        errors.append(f"read {len(seen)} packages instead of {len(MODULES) + 1}")
    return errors


def check_games() -> list[str]:
    """Check that every game has its own description.

    Returns:
        Descriptions of the problems found.
    """
    games = ROOT / "backend/src/aigameforge/games"
    names = [
        p.stem
        for p in games.glob("*.py")
        if "    spec = GameSpec(" in p.read_text(encoding="utf-8")
    ]
    return [
        f"game without a description: {n}"
        for n in names
        if not read(f"docs/games/{n.replace('_', '-')}.md")
    ]


def check_language() -> list[str]:
    """Check that no text with Polish letters is left in the project.

    Returns:
        Descriptions of the problems found.
    """
    errors = []
    for path in ROOT.rglob("*"):
        relative = path.relative_to(ROOT)
        if SKIPPED_DIRS & set(relative.parts) or not path.is_file():
            continue
        if path.suffix in TEXT_FILES or path.name == "Makefile":
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if POLISH_LETTERS.search(line):
                    errors.append(f"{relative}:{number}: Polish text")
    return errors


def main() -> int:
    """Run all checks and return the exit code.

    Returns:
        0 when everything is right, otherwise 1.
    """
    failed = False
    for check in (check_files, check_links, check_architecture, check_games, check_language):
        errors = check()
        failed = failed or bool(errors)
        print(f"{'FAIL' if errors else 'OK  '} {check.__name__}")
        for error in errors:
            print(f"     - {error}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
