"""REL-020: compose / Dockerfile artifacts exist and are well-formed enough to ship."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_compose_services_defined() -> None:
    data = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert set(data["services"]) >= {"console", "worker", "redis"}
    assert "ifb_data" in data["volumes"]
    console = data["services"]["console"]
    assert "8788" in str(console.get("ports") or console.get("expose") or "8788")
    worker = data["services"]["worker"]
    assert "queue" in " ".join(worker["command"])


def test_dockerfile_has_healthcheck_and_frontend_stage() -> None:
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "AS frontend" in text
    assert "HEALTHCHECK" in text
    assert "console" in text and "serve" in text


def test_compose_docs_and_env_example_exist() -> None:
    assert (ROOT / "deploy" / "COMPOSE.md").is_file()
    assert (ROOT / "deploy" / "INIT.md").is_file()
    assert (ROOT / "deploy" / "INSTALL.md").is_file()
    assert (ROOT / "deploy" / "UPGRADE.md").is_file()
    assert (ROOT / "deploy" / "upgrade.sh").is_file()
    assert (ROOT / "deploy" / "LOGGING.md").is_file()
    assert (ROOT / "deploy" / "ACCEPTANCE.md").is_file()
    assert (ROOT / "deploy" / "compose.env.example").is_file()
    assert (ROOT / "deploy" / "compose.fleet.yml").is_file()
    assert (ROOT / "deploy" / "compose-up.sh").is_file()
    assert (ROOT / "deploy" / "backup.sh").is_file()
    fleet = yaml.safe_load(
        (ROOT / "deploy" / "compose.fleet.yml").read_text(encoding="utf-8")
    )
    assert fleet["queue_backend"] == "redis"
    assert fleet["queue_enabled"] is True


def test_rel030_readme_and_setup_guides() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "两条使用路径" in readme
    assert "deploy/INSTALL.md" in readme
    assert "docs/GITHUB_APP_SETUP.md" in readme
    assert "docs/PROVIDER_SETUP.md" in readme
    assert (ROOT / "docs" / "GITHUB_APP_SETUP.md").is_file()
    assert (ROOT / "docs" / "PROVIDER_SETUP.md").is_file()
    assert "OAuth App" in (ROOT / "docs" / "GITHUB_APP_SETUP.md").read_text(
        encoding="utf-8"
    )
    assert "LiteLLM" in (ROOT / "docs" / "PROVIDER_SETUP.md").read_text(encoding="utf-8")


def test_rel038_examples_pack() -> None:
    import json

    import yaml

    from issue_fix_bot.platform.workflow_manager import validate_workflow_schema

    root_ex = ROOT / "examples"
    assert (root_ex / "README.md").is_file()
    assert (root_ex / "demo-checklist.md").is_file()
    bot = yaml.safe_load(
        (root_ex / "bot-config" / "issue-fix-bot.yml").read_text(encoding="utf-8")
    )
    assert bot["model"]
    assert "allowed_paths" in bot
    fleet = yaml.safe_load(
        (root_ex / "fleet" / "issue-fix-bot.fleet.yml").read_text(encoding="utf-8")
    )
    assert "repositories" in fleet
    skill = (root_ex / "skills" / "hello-review.md").read_text(encoding="utf-8")
    assert skill.lstrip().startswith("---")
    schema = json.loads(
        (root_ex / "workflow" / "minimal-schema.json").read_text(encoding="utf-8")
    )
    validated = validate_workflow_schema(schema)
    assert len(validated["nodes"]) >= 4
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "examples/README.md" in readme


def test_rel034_035_skills_workflow_guides() -> None:
    skills = (ROOT / "docs" / "SKILLS_GUIDE.md").read_text(encoding="utf-8")
    flows = (ROOT / "docs" / "WORKFLOW_GUIDE.md").read_text(encoding="utf-8")
    assert "SkillGrant" in skills or "grant" in skills.lower()
    assert "/api/skills" in skills
    assert "from-orchestration" in flows
    assert "quality" in flows.lower()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/SKILLS_GUIDE.md" in readme
    assert "docs/WORKFLOW_GUIDE.md" in readme


def test_rel036_community_and_license_files() -> None:
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "PolyForm Noncommercial License 1.0.0" in license_text
    assert "Required Notice:" in license_text
    for name in (
        "CONTRIBUTING.md",
        "SECURITY.md",
        "CHANGELOG.md",
        "COMMERCIAL.md",
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".github/ISSUE_TEMPLATE/bug_report.md",
        ".github/ISSUE_TEMPLATE/feature_request.md",
    ):
        assert (ROOT / name).is_file(), name
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "PolyForm Noncommercial" in readme
    assert "COMMERCIAL.md" in readme
