"""P8 Skills: markdown skill format, publish, safety scan, authorized load."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.store import PlatformStore, SkillRow, SkillVersionRow
from issue_fix_bot.process import SECRET_VALUE_PATTERNS

_FRONTMATTER_RE = re.compile(
    r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL
)
_DANGEROUS_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?previous\s+instructions"),
    re.compile(r"(?i)exfiltrat"),
    re.compile(r"(?i)curl\s+[^\n]*\$\{?(?:TOKEN|SECRET|PASSWORD|API_KEY)"),
    re.compile(r"(?i)rm\s+-rf\s+/"),
]

BUILTIN_SKILLS: list[dict[str, Any]] = [
    {
        "slug": "patch-hygiene",
        "name": "Patch Hygiene",
        "description": "Keep patches small, reviewable, and path-policy safe.",
        "roles": ["coder"],
        "content": (
            "---\n"
            "name: patch-hygiene\n"
            "description: Keep patches small and safe\n"
            "version: 1\n"
            "---\n"
            "# Patch Hygiene\n\n"
            "- Prefer minimal diffs.\n"
            "- Never touch secrets, `.env`, or workflow secrets.\n"
            "- Stay within allowed paths.\n"
        ),
    },
    {
        "slug": "pr-review-checklist",
        "name": "PR Review Checklist",
        "description": "Structured review prompts for reviewer agents.",
        "roles": ["reviewer"],
        "content": (
            "---\n"
            "name: pr-review-checklist\n"
            "description: Review checklist\n"
            "version: 1\n"
            "---\n"
            "# PR Review Checklist\n\n"
            "- Correctness and regressions\n"
            "- Security and secrets\n"
            "- Tests and failure modes\n"
            "- Do not approve or merge\n"
        ),
    },
    {
        "slug": "test-focus",
        "name": "Test Focus",
        "description": "Guide tester agents to targeted verification.",
        "roles": ["tester"],
        "content": (
            "---\n"
            "name: test-focus\n"
            "description: Focused testing guidance\n"
            "version: 1\n"
            "---\n"
            "# Test Focus\n\n"
            "- Run the configured test command.\n"
            "- Summarize failures with evidence.\n"
            "- Avoid unrelated code changes.\n"
        ),
    },
]


@dataclass(frozen=True)
class ParsedSkillDocument:
    name: str | None
    description: str | None
    version: int | None
    body: str
    raw: str


@dataclass(frozen=True)
class SkillScanResult:
    ok: bool
    status: str
    notes: list[str]


@dataclass(frozen=True)
class LoadedSkill:
    skill: SkillRow
    version: SkillVersionRow


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def parse_skill_document(raw: str) -> ParsedSkillDocument:
    text = (raw or "").strip("\ufeff")
    match = _FRONTMATTER_RE.match(text)
    meta: dict[str, str] = {}
    body = text
    if match:
        fm, body = match.group(1), match.group(2)
        for line in fm.splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip().strip("\"'")
    version = None
    if meta.get("version"):
        try:
            version = int(meta["version"])
        except ValueError:
            version = None
    return ParsedSkillDocument(
        name=meta.get("name") or None,
        description=meta.get("description") or None,
        version=version,
        body=body.strip(),
        raw=text if text.endswith("\n") else text + "\n",
    )


def checksum_content(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def scan_skill_content(content: str) -> SkillScanResult:
    notes: list[str] = []
    for pattern in SECRET_VALUE_PATTERNS:
        if pattern.search(content):
            notes.append("secret_like_token")
            break
    for pattern in _DANGEROUS_PATTERNS:
        if pattern.search(content):
            notes.append(f"dangerous_pattern:{pattern.pattern}")
    if len(content) > 200_000:
        notes.append("content_too_large")
    if notes:
        return SkillScanResult(ok=False, status="REJECTED", notes=notes)
    return SkillScanResult(ok=True, status="PASSED", notes=["clean"])


def load_skill_file(path: Path) -> ParsedSkillDocument:
    raw = Path(path).read_text(encoding="utf-8")
    return parse_skill_document(raw)


def ensure_builtin_skills(store: PlatformStore, *, tenant_id: int) -> list[SkillRow]:
    store.ensure_builtin_agent_templates(tenant_id)
    templates = {
        t.role: t for t in store.list_agent_templates(tenant_id) if t.enabled
    }
    out: list[SkillRow] = []
    for spec in BUILTIN_SKILLS:
        existing = store.get_skill_by_slug(tenant_id=tenant_id, slug=spec["slug"])
        if existing is None:
            skill, version = store.create_skill(
                tenant_id=tenant_id,
                slug=spec["slug"],
                name=spec["name"],
                description=spec.get("description"),
                content=spec["content"],
                source="builtin",
                builtin=True,
                publish=True,
            )
        else:
            skill = existing
            version = store.latest_skill_version(
                tenant_id=tenant_id, skill_id=skill.id, published_only=True
            )
            if version is None:
                version = store.add_skill_version(
                    tenant_id=tenant_id,
                    skill_id=skill.id,
                    content=spec["content"],
                    publish=True,
                )
        for role in spec.get("roles") or []:
            template = templates.get(role)
            if template is None:
                continue
            store.grant_skill(
                tenant_id=tenant_id,
                skill_id=skill.id,
                template_id=template.id,
            )
        out.append(skill)
    return store.list_skills(tenant_id)


def publish_skill_version(
    store: PlatformStore,
    *,
    tenant_id: int,
    skill_id: str,
    content: str,
    created_by: int | None = None,
) -> SkillVersionRow:
    parsed = parse_skill_document(content)
    scan = scan_skill_content(parsed.raw)
    if not scan.ok:
        raise ValueError(f"skill_scan_rejected:{','.join(scan.notes)}")
    return store.add_skill_version(
        tenant_id=tenant_id,
        skill_id=skill_id,
        content=parsed.raw,
        publish=True,
        scan_status=scan.status,
        scan_notes=";".join(scan.notes),
        created_by=created_by,
    )


def resolve_skills_for_template(
    store: PlatformStore,
    *,
    tenant_id: int,
    template_id: str,
) -> list[LoadedSkill]:
    """Return published skills authorized for this template (or tenant-wide)."""
    ensure_builtin_skills(store, tenant_id=tenant_id)
    grants = store.list_skill_grants(
        tenant_id=tenant_id, template_id=template_id, include_tenant_wide=True
    )
    loaded: list[LoadedSkill] = []
    seen: set[str] = set()
    for grant in grants:
        if grant.skill_id in seen:
            continue
        skill = store.get_skill(tenant_id=tenant_id, skill_id=grant.skill_id)
        if skill is None or not skill.enabled:
            continue
        version = store.latest_skill_version(
            tenant_id=tenant_id, skill_id=skill.id, published_only=True
        )
        if version is None or version.scan_status == "REJECTED":
            continue
        seen.add(skill.id)
        loaded.append(LoadedSkill(skill=skill, version=version))
    loaded.sort(key=lambda item: item.skill.slug)
    return loaded
