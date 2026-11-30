import subprocess
import sys
from pathlib import Path

from minisweagent.models.test_models import DeterministicModel, make_output

from issue_fix_bot import agent_runner
from issue_fix_bot.config import BotConfig
from issue_fix_bot.models import RunContext


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def test_run_agent_with_deterministic_model(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "tests" / "test_app.py").write_text(
        "from src.app import VALUE\n\n\ndef test_value() -> None:\n    assert VALUE == 2\n",
        encoding="utf-8",
    )
    git(repo, "init")
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")

    python_exe = sys.executable.replace("\\", "/")
    edit_command = (
        f'"{python_exe}" -c "from pathlib import Path; '
        "Path('src/app.py').write_text('VALUE = 2\\n')\""
    )
    finish_command = (
        f"\"{python_exe}\" -c \"print('COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT'); print('fixed')\""
    )
    outputs = [
        make_output("", [{"command": edit_command}]),
        make_output("", [{"command": finish_command}]),
    ]
    monkeypatch.setattr(
        agent_runner,
        "LitellmModel",
        lambda **kwargs: DeterministicModel(outputs=outputs, cost_per_call=0),
    )

    context = RunContext(
        repository="local/test",
        issue_number=1,
        issue_title="Update VALUE",
        issue_body="Set VALUE to 2",
        issue_comments=[],
        base_branch="main",
        base_sha="test",
        triggered_by="tester",
        trigger_comment_id=1,
        model_name="deterministic",
        config=BotConfig(
            test_command=f'"{python_exe}" -m pytest',
            allowed_paths=["src/**", "tests/**"],
            max_steps=3,
            timeout_seconds=120,
            cost_limit=3.0,
        ),
    )
    output_dir = tmp_path / "output"

    result = agent_runner.run_agent(context, repo, output_dir)

    assert result.status == "success", result.model_dump_json()
    assert result.exit_status == "Submitted"
    assert result.changed_files == ["src/app.py"]
    assert result.test.status == "passed"
    assert (output_dir / "changes.patch").exists()
    assert (output_dir / "agent-result.json").exists()
    assert (output_dir / "agent-log.json").exists()
