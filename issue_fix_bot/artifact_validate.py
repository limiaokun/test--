"""EXE-026: Patch / Commit artifact validation for sandbox execution outputs."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# CalledProcessError is raised by patch._git(check=True) on inspect failures.

from issue_fix_bot.config import BotConfig
from issue_fix_bot.patch import (
    PathPolicyError,
    PatchError,
    inspect_patch_paths,
    validate_changed_paths,
)
from issue_fix_bot.process import sanitize_text

_DIFF_HINT_RE = re.compile(
    rb"(?m)^(?:diff --git |--- |\+\+\+ |Binary files |GIT binary patch)"
)
# High-signal secret shapes inside patch text (guardrail, not a full scanner).
_SECRET_LINE_RE = re.compile(
    r"(?i)("
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    r"|AKIA[0-9A-Z]{16}"
    r"|gh[pousr]_[A-Za-z0-9_]{20,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}"
    r"|sk-[A-Za-z0-9]{20,}"
    r"|api[_-]?key\s*[:=]\s*['\"][^'\"]{12,}"
    r"|password\s*[:=]\s*['\"][^'\"]{8,}"
    r")"
)


@dataclass
class CheckItem:
    id: str
    ok: bool
    detail: str = ""


@dataclass
class ArtifactValidationReport:
    ok: bool
    kind: str  # patch | commit | bundle
    checks: list[CheckItem] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    base_commit: str | None = None
    head_commit: str | None = None
    patch_bytes: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "kind": self.kind,
            "checks": [asdict(c) for c in self.checks],
            "changed_files": list(self.changed_files),
            "base_commit": self.base_commit,
            "head_commit": self.head_commit,
            "patch_bytes": self.patch_bytes,
            "error": self.error,
        }


class ArtifactValidationError(RuntimeError):
    def __init__(self, message: str, report: ArtifactValidationReport | None = None):
        super().__init__(message)
        self.report = report


def _git_text(repo_dir: Path, *args: str) -> tuple[int, str]:
    completed = subprocess.run(
        ["git", *args],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    out = (completed.stdout or "").strip()
    err = (completed.stderr or "").strip()
    return completed.returncode, out or err


def _head_sha(repo_dir: Path) -> str | None:
    code, out = _git_text(repo_dir, "rev-parse", "HEAD")
    return out if code == 0 and out else None


def _commit_exists(repo_dir: Path, sha: str) -> bool:
    code, _ = _git_text(repo_dir, "cat-file", "-e", f"{sha}^{{commit}}")
    return code == 0


def resolve_validation_base_commit(
    repo_dir: Path, base_sha: str | None
) -> str | None:
    """Return base_sha only when it is a real commit in the worktree."""
    if not base_sha or not str(base_sha).strip():
        return None
    sha = str(base_sha).strip()
    if set(sha) == {"0"}:
        return None
    return sha if _commit_exists(repo_dir, sha) else None


def _paths_between(repo_dir: Path, base: str, head: str = "HEAD") -> list[str]:
    code, out = _git_text(repo_dir, "diff", "--name-only", "-z", f"{base}..{head}")
    if code != 0:
        return []
    # -z with text mode may mangling; use bytes path via subprocess again.
    completed = subprocess.run(
        ["git", "diff", "--name-only", "-z", f"{base}..{head}"],
        cwd=str(repo_dir),
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        return []
    return [p.decode("utf-8", errors="replace") for p in completed.stdout.split(b"\0") if p]


def _scan_secrets(text: str) -> list[str]:
    hits: list[str] = []
    for match in _SECRET_LINE_RE.finditer(text):
        snippet = match.group(0)
        hits.append(sanitize_text(snippet[:48]))
        if len(hits) >= 5:
            break
    return hits


def validate_patch_artifact(
    repo_dir: Path,
    patch_path: Path,
    config: BotConfig,
    *,
    base_commit: str | None = None,
    expected_paths: list[str] | None = None,
) -> ArtifactValidationReport:
    """Validate a generated changes.patch against policy + applyability."""
    checks: list[CheckItem] = []
    root = Path(repo_dir)
    patch = Path(patch_path)
    head = _head_sha(root)

    if not patch.is_file():
        report = ArtifactValidationReport(
            ok=False,
            kind="patch",
            checks=[CheckItem(id="patch.exists", ok=False, detail="missing")],
            base_commit=base_commit,
            head_commit=head,
            error="patch file missing",
        )
        return report

    raw = patch.read_bytes()
    size = len(raw)
    checks.append(
        CheckItem(
            id="patch.nonempty",
            ok=size > 0,
            detail=f"bytes={size}",
        )
    )
    checks.append(
        CheckItem(
            id="patch.size",
            ok=size <= int(config.max_patch_bytes),
            detail=f"{size} <= {config.max_patch_bytes}",
        )
    )
    checks.append(
        CheckItem(
            id="patch.format",
            ok=bool(_DIFF_HINT_RE.search(raw)),
            detail="git diff / binary patch markers",
        )
    )

    text = raw.decode("utf-8", errors="replace")
    secret_hits = _scan_secrets(text)
    checks.append(
        CheckItem(
            id="patch.no_secrets",
            ok=not secret_hits,
            detail="clean" if not secret_hits else f"hits={secret_hits}",
        )
    )

    if base_commit:
        present = _commit_exists(root, base_commit)
        checks.append(
            CheckItem(
                id="patch.base_commit",
                ok=present,
                detail=base_commit[:12] if present else f"missing {base_commit[:12]}",
            )
        )

    changed: list[str] = []
    try:
        changed = inspect_patch_paths(root, patch)
        checks.append(
            CheckItem(
                id="patch.inspect",
                ok=bool(changed),
                detail=f"files={len(changed)}",
            )
        )
        validated = validate_changed_paths(changed, config, repo_dir=root)
        changed = validated
        checks.append(CheckItem(id="patch.path_policy", ok=True, detail="ok"))
    except (PatchError, PathPolicyError, OSError, subprocess.CalledProcessError) as exc:
        detail = str(exc)[:300]
        if isinstance(exc, subprocess.CalledProcessError):
            detail = (
                (exc.stderr or exc.stdout or b"")
                .decode("utf-8", errors="replace")[:300]
                or detail
            )
        checks.append(CheckItem(id="patch.inspect", ok=False, detail=detail))
        checks.append(CheckItem(id="patch.path_policy", ok=False, detail="skipped"))

    if expected_paths is not None and changed:
        expected_set = set(expected_paths)
        actual_set = set(changed)
        checks.append(
            CheckItem(
                id="patch.expected_paths",
                ok=expected_set == actual_set,
                detail=(
                    "match"
                    if expected_set == actual_set
                    else f"expected={sorted(expected_set)} actual={sorted(actual_set)}"
                ),
            )
        )

    # Dry apply --cached --check against HEAD index (works even if worktree is dirty).
    try:
        import os
        import tempfile

        from issue_fix_bot.patch import _git

        with tempfile.TemporaryDirectory(prefix="ifb-patch-check-") as temp_dir:
            env = os.environ.copy()
            env["GIT_INDEX_FILE"] = str(Path(temp_dir) / "index")
            _git(root, "read-tree", "HEAD", env=env)
            check = _git(
                root,
                "apply",
                "--cached",
                "--check",
                str(patch.resolve()),
                env=env,
                check=False,
            )
        checks.append(
            CheckItem(
                id="patch.apply_check",
                ok=check.returncode == 0,
                detail=(
                    "ok"
                    if check.returncode == 0
                    else (check.stderr or check.stdout or b"")
                    .decode("utf-8", errors="replace")[:200]
                ),
            )
        )
    except OSError as exc:
        checks.append(CheckItem(id="patch.apply_check", ok=False, detail=str(exc)))

    ok = all(c.ok for c in checks)
    error = None if ok else "; ".join(c.id for c in checks if not c.ok)
    return ArtifactValidationReport(
        ok=ok,
        kind="patch",
        checks=checks,
        changed_files=changed,
        base_commit=base_commit,
        head_commit=head,
        patch_bytes=size,
        error=error,
    )


def validate_commit_artifact(
    repo_dir: Path,
    config: BotConfig,
    *,
    base_commit: str,
    expected_paths: list[str] | None = None,
) -> ArtifactValidationReport:
    """Validate commits since base_commit (paths + reachability)."""
    checks: list[CheckItem] = []
    root = Path(repo_dir)
    head = _head_sha(root)

    base_ok = bool(base_commit) and _commit_exists(root, base_commit)
    checks.append(
        CheckItem(
            id="commit.base_present",
            ok=base_ok,
            detail=base_commit[:12] if base_ok else "missing base",
        )
    )
    checks.append(
        CheckItem(
            id="commit.head_present",
            ok=bool(head),
            detail=(head or "")[:12],
        )
    )

    advanced = bool(head and base_commit and head != base_commit)
    checks.append(
        CheckItem(
            id="commit.advanced",
            ok=advanced,
            detail=f"base={base_commit[:12] if base_commit else None} head={(head or '')[:12]}",
        )
    )

    changed: list[str] = []
    if base_ok and head:
        changed = _paths_between(root, base_commit, head)
        try:
            if changed:
                changed = validate_changed_paths(changed, config, repo_dir=root)
            checks.append(
                CheckItem(
                    id="commit.path_policy",
                    ok=True,
                    detail=f"files={len(changed)}",
                )
            )
        except PathPolicyError as exc:
            checks.append(
                CheckItem(id="commit.path_policy", ok=False, detail=str(exc)[:300])
            )

        if expected_paths is not None:
            checks.append(
                CheckItem(
                    id="commit.expected_paths",
                    ok=set(expected_paths) == set(changed),
                    detail=f"expected={len(expected_paths)} actual={len(changed)}",
                )
            )

        # Subject line of tip commit
        code, subject = _git_text(root, "log", "-1", "--pretty=%s", head)
        checks.append(
            CheckItem(
                id="commit.message",
                ok=code == 0 and bool(subject.strip()),
                detail=(subject or "")[:120],
            )
        )

    ok = all(c.ok for c in checks)
    return ArtifactValidationReport(
        ok=ok,
        kind="commit",
        checks=checks,
        changed_files=changed,
        base_commit=base_commit,
        head_commit=head,
        error=None if ok else "; ".join(c.id for c in checks if not c.ok),
    )


def validate_execution_artifacts(
    *,
    repo_dir: Path,
    artifact_dir: Path,
    config: BotConfig,
    base_commit: str | None = None,
    expected_paths: list[str] | None = None,
    require_patch: bool = True,
) -> ArtifactValidationReport:
    """Bundle validation for a sandbox run's artifact directory (EXE-026)."""
    artifact_dir = Path(artifact_dir)
    patch_path = artifact_dir / "changes.patch"
    checks: list[CheckItem] = []
    changed: list[str] = []
    patch_bytes: int | None = None
    head = _head_sha(Path(repo_dir))

    if patch_path.is_file():
        patch_report = validate_patch_artifact(
            repo_dir,
            patch_path,
            config,
            base_commit=base_commit,
            expected_paths=expected_paths,
        )
        checks.extend(patch_report.checks)
        changed = list(patch_report.changed_files)
        patch_bytes = patch_report.patch_bytes
    else:
        checks.append(
            CheckItem(
                id="bundle.patch_present",
                ok=not require_patch,
                detail="missing changes.patch",
            )
        )

    if base_commit and head and head != base_commit:
        commit_report = validate_commit_artifact(
            repo_dir,
            config,
            base_commit=base_commit,
            expected_paths=expected_paths if not changed else None,
        )
        # Prefix ids to avoid collisions
        for item in commit_report.checks:
            checks.append(
                CheckItem(id=f"bundle.{item.id}", ok=item.ok, detail=item.detail)
            )
        if not changed and commit_report.changed_files:
            changed = list(commit_report.changed_files)

    ok = all(c.ok for c in checks) if checks else False
    report = ArtifactValidationReport(
        ok=ok,
        kind="bundle",
        checks=checks,
        changed_files=changed,
        base_commit=base_commit,
        head_commit=head,
        patch_bytes=patch_bytes,
        error=None if ok else "; ".join(c.id for c in checks if not c.ok),
    )
    write_validation_report(artifact_dir, report)
    return report


def write_validation_report(
    artifact_dir: Path, report: ArtifactValidationReport
) -> Path:
    dest = Path(artifact_dir)
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / "patch-validation.json"
    path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def assert_valid_patch(
    repo_dir: Path,
    patch_path: Path,
    config: BotConfig,
    *,
    base_commit: str | None = None,
    expected_paths: list[str] | None = None,
) -> ArtifactValidationReport:
    report = validate_patch_artifact(
        repo_dir,
        patch_path,
        config,
        base_commit=base_commit,
        expected_paths=expected_paths,
    )
    if not report.ok:
        raise ArtifactValidationError(
            report.error or "patch validation failed", report=report
        )
    return report
