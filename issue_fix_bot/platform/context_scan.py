"""Lightweight Project Context scanning and package builders."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

SCANNER_VERSION = "context-scan/0.1"

_IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".issue-fix-bot",
    "node_modules",
    "dist",
    "build",
    "out",
    "coverage",
    "__pycache__",
    ".venv",
    "venv",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".next",
    ".turbo",
    "target",
    "vendor",
}

_IGNORE_FILES = {
    ".env",
    ".env.local",
    ".env.production",
    "credentials.json",
    "secrets.json",
}

_LANG_BY_EXT = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".cpp": "C++",
    ".c": "C",
    ".swift": "Swift",
    ".scala": "Scala",
    ".md": "Markdown",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".json": "JSON",
    ".sql": "SQL",
}

_MAX_FILES = 2000
_MAX_README_CHARS = 4000


def empty_package() -> dict[str, Any]:
    return {
        "identity": {"name": "", "purpose": ""},
        "tech_stack": {"languages": [], "frameworks": [], "dependencies": []},
        "structure": {"root_dirs": [], "modules": [], "file_count": 0},
        "architecture": "",
        "conventions": "",
        "summary": "",
    }


def package_from_metadata(
    *,
    project_name: str,
    project_description: str | None = None,
    repository: str | None = None,
    default_branch: str | None = None,
) -> dict[str, Any]:
    package = empty_package()
    package["identity"]["name"] = project_name
    purpose_bits = []
    if project_description:
        purpose_bits.append(project_description.strip())
    if repository:
        purpose_bits.append(f"GitHub repository: {repository}")
    if default_branch:
        purpose_bits.append(f"default branch: {default_branch}")
    package["identity"]["purpose"] = " · ".join(purpose_bits)
    package["summary"] = (
        f"Bootstrap context for {project_name}"
        + (f" ({repository})" if repository else "")
        + ". Edit and confirm before using in planning."
    )
    return package


def scan_local_tree(
    root: Path,
    *,
    project_name: str | None = None,
    repository: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], str | None]:
    """Scan a local directory into a Context Package.

    Returns (package, sources, commit_sha_hint).
    commit_sha_hint is None unless ``.git/HEAD`` resolves to a detached SHA.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("scan_root_not_found")

    package = empty_package()
    package["identity"]["name"] = project_name or root.name
    if repository:
        package["identity"]["purpose"] = f"Scanned from local tree for {repository}"

    sources: list[dict[str, Any]] = []
    lang_counter: Counter[str] = Counter()
    root_dirs: list[str] = []
    modules: list[str] = []
    file_count = 0
    readme_text = ""

    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        parts = Path(rel).parts
        if any(part in _IGNORE_DIRS for part in parts):
            continue
        if path.is_dir():
            if len(parts) == 1:
                root_dirs.append(parts[0])
            continue
        if path.name in _IGNORE_FILES or path.name.startswith(".env"):
            continue
        if path.stat().st_size > 1_000_000:
            continue
        file_count += 1
        if file_count > _MAX_FILES:
            break
        ext = path.suffix.lower()
        lang = _LANG_BY_EXT.get(ext)
        if lang:
            lang_counter[lang] += 1
        if len(parts) >= 2 and parts[0] not in modules:
            modules.append(parts[0])
        if path.name.lower().startswith("readme") and not readme_text:
            try:
                readme_text = path.read_text(encoding="utf-8", errors="ignore")[
                    :_MAX_README_CHARS
                ]
                sources.append(
                    {
                        "kind": "readme",
                        "path": rel,
                        "chars": len(readme_text),
                    }
                )
            except OSError:
                pass

    for name in ("package.json", "pyproject.toml", "Cargo.toml", "go.mod", "pom.xml"):
        candidate = root / name
        if candidate.is_file():
            sources.append({"kind": "manifest", "path": name})
            _enrich_frameworks(package, name, candidate)

    package["tech_stack"]["languages"] = [
        lang for lang, _ in lang_counter.most_common(8)
    ]
    package["structure"]["root_dirs"] = sorted(root_dirs)[:40]
    package["structure"]["modules"] = modules[:40]
    package["structure"]["file_count"] = file_count
    if readme_text:
        package["summary"] = readme_text[:800]
        first_line = next(
            (ln.strip("# ").strip() for ln in readme_text.splitlines() if ln.strip()),
            "",
        )
        if first_line and not package["identity"]["purpose"]:
            package["identity"]["purpose"] = first_line[:240]
    else:
        package["summary"] = (
            f"Local scan of {root.name}: {file_count} files, "
            f"langs={', '.join(package['tech_stack']['languages']) or 'unknown'}."
        )

    sources.append(
        {
            "kind": "tree",
            "path": ".",
            "file_count": file_count,
            "ignored_dirs": sorted(_IGNORE_DIRS),
        }
    )
    commit_hint = _read_git_head_sha(root)
    return package, sources, commit_hint


def _enrich_frameworks(package: dict[str, Any], name: str, path: Path) -> None:
    frameworks = package["tech_stack"]["frameworks"]
    deps = package["tech_stack"]["dependencies"]
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return
    if name == "package.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return
        for key in ("dependencies", "devDependencies"):
            block = data.get(key) or {}
            if isinstance(block, dict):
                for dep in list(block)[:30]:
                    if dep not in deps:
                        deps.append(dep)
        for marker, label in (
            ("react", "React"),
            ("vue", "Vue"),
            ("next", "Next.js"),
            ("vite", "Vite"),
            ("express", "Express"),
        ):
            if marker in deps and label not in frameworks:
                frameworks.append(label)
    elif name == "pyproject.toml":
        if "fastapi" in text.lower() and "FastAPI" not in frameworks:
            frameworks.append("FastAPI")
        if "django" in text.lower() and "Django" not in frameworks:
            frameworks.append("Django")
        if "flask" in text.lower() and "Flask" not in frameworks:
            frameworks.append("Flask")
    elif name == "Cargo.toml" and "Rust" not in frameworks:
        frameworks.append("Rust/Cargo")
    elif name == "go.mod" and "Go modules" not in frameworks:
        frameworks.append("Go modules")


def _read_git_head_sha(root: Path) -> str | None:
    head = root / ".git" / "HEAD"
    if not head.is_file():
        return None
    try:
        content = head.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if content.startswith("ref:"):
        ref = content.split(":", 1)[1].strip()
        ref_path = root / ".git" / ref
        if ref_path.is_file():
            try:
                return ref_path.read_text(encoding="utf-8").strip()[:40] or None
            except OSError:
                return None
        return None
    if len(content) >= 7:
        return content[:40]
    return None
