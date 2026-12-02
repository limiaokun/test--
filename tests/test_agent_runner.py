import json
import subprocess
import sys
from pathlib import Path

from minisweagent.models.test_models import DeterministicModel, make_output

from issue_fix_bot import agent_runner
from issue_fix_bot.config import BotConfig
from issue_fix_bot.models import RunContext
from issue_fix_bot.sandbox import SafeLocalEnvironment


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def init_repo(tmp_path: Path) -> Path:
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
    return repo


def make_context(repo: Path, python_exe: str) -> RunContext:
    return RunContext(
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
            sandbox="local",
        ),
    )


def finish_command(python_exe: str, message: str = "fixed") -> str:
    escaped = message.replace("\\", "\\\\").replace("'", "\\'")
    return (
        f'"{python_exe}" -c "print(\'COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\'); '
        f"print('{escaped}')\""
    )


def edit_command(python_exe: str, value: int) -> str:
    return (
        f'"{python_exe}" -c "from pathlib import Path; '
        f"Path('src/app.py').write_text('VALUE = {value}\\n')\""
    )


def use_deterministic_model(monkeypatch, outputs: list[dict]) -> None:
    monkeypatch.setattr(
        agent_runner,
        "LitellmModel",
        lambda **kwargs: DeterministicModel(outputs=outputs, cost_per_call=0),
    )


def test_run_agent_with_deterministic_model(tmp_path: Path, monkeypatch) -> None:
    repo = init_repo(tmp_path)
    python_exe = sys.executable.replace("\\", "/")
    outputs = [
        make_output("", [{"command": edit_command(python_exe, 2)}]),
        make_output("", [{"command": finish_command(python_exe)}]),
    ]
    use_deterministic_model(monkeypatch, outputs)
    output_dir = tmp_path / "output"

    result = agent_runner.run_agent(make_context(repo, python_exe), repo, output_dir)

    assert result.status == "success", result.model_dump_json()
    assert result.exit_status == "Submitted"
    assert result.changed_files == ["src/app.py"]
    assert result.test.status == "passed"
    assert (output_dir / "changes.patch").exists()
    assert (output_dir / "agent-result.json").exists()
    assert (output_dir / "agent-log.json").exists()


def test_run_agent_fails_when_no_changes(tmp_path: Path, monkeypatch) -> None:
    repo = init_repo(tmp_path)
    python_exe = sys.executable.replace("\\", "/")
    use_deterministic_model(
        monkeypatch,
        [make_output("", [{"command": finish_command(python_exe)}])],
    )
    output_dir = tmp_path / "output"

    result = agent_runner.run_agent(make_context(repo, python_exe), repo, output_dir)

    assert result.status == "failed"
    assert "NoChangesError" in (result.error or "")
    assert result.changed_files == []
    assert result.patch_file is None
    assert result.test.status == "not_run"
    assert not (output_dir / "changes.patch").exists()


def test_run_agent_fails_when_tests_fail(tmp_path: Path, monkeypatch) -> None:
    repo = init_repo(tmp_path)
    python_exe = sys.executable.replace("\\", "/")
    outputs = [
        make_output("", [{"command": edit_command(python_exe, 3)}]),
        make_output("", [{"command": finish_command(python_exe)}]),
    ]
    use_deterministic_model(monkeypatch, outputs)
    output_dir = tmp_path / "output"

    result = agent_runner.run_agent(make_context(repo, python_exe), repo, output_dir)

    assert result.status == "failed"
    assert result.error == "configured test command failed"
    assert result.changed_files == ["src/app.py"]
    assert result.patch_file == "changes.patch"
    assert result.test.status == "failed"
    assert result.test.returncode != 0
    assert "failed" in result.test.output
    assert (output_dir / "changes.patch").exists()


def test_run_agent_explain_mode_skips_patch_and_tests(tmp_path: Path, monkeypatch) -> None:
    repo = init_repo(tmp_path)
    python_exe = sys.executable.replace("\\", "/")
    use_deterministic_model(
        monkeypatch,
        [
            make_output(
                "",
                [{"command": finish_command(python_exe, "Likely bug in src/app.py")}],
            )
        ],
    )
    output_dir = tmp_path / "output"
    context = make_context(repo, python_exe)
    context.mode = "explain"

    result = agent_runner.run_agent(context, repo, output_dir)

    assert result.status == "success", result.model_dump_json()
    assert result.exit_status == "Submitted"
    assert "Likely bug in src/app.py" in result.submission
    assert result.changed_files == []
    assert result.patch_file is None
    assert result.test.status == "not_run"
    assert not (output_dir / "changes.patch").exists()


def test_run_agent_explain_mode_fails_when_tree_is_dirty(tmp_path: Path, monkeypatch) -> None:
    repo = init_repo(tmp_path)
    python_exe = sys.executable.replace("\\", "/")
    outputs = [
        make_output("", [{"command": edit_command(python_exe, 9)}]),
        make_output(
            "",
            [{"command": finish_command(python_exe, "should not accept dirty tree")}],
        ),
    ]
    use_deterministic_model(monkeypatch, outputs)
    output_dir = tmp_path / "output"
    context = make_context(repo, python_exe)
    context.mode = "explain"

    result = agent_runner.run_agent(context, repo, output_dir)

    assert result.status == "failed"
    assert "explain mode modified the working tree" in (result.error or "")
    assert result.test.status == "not_run"
    assert result.patch_file is None


def test_run_agent_failsover_to_next_model(tmp_path: Path, monkeypatch) -> None:
    repo = init_repo(tmp_path)
    python_exe = sys.executable.replace("\\", "/")
    context = make_context(repo, python_exe)
    context.mode = "explain"
    context.model_name = "primary/model"
    context.model_candidates = ["primary/model", "fallback/model"]
    context.config.sandbox = "local"

    class BoomModel:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.cost = 0.01
            self.n_calls = 1

    class OkModel:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    created: list[str] = []

    def fake_litellm(**kwargs):
        name = kwargs["model_name"]
        created.append(name)
        if name == "primary/model":
            return BoomModel(**kwargs)
        return OkModel(**kwargs)

    class BoomAgent:
        def __init__(self, model, *args, **kwargs) -> None:
            self.model = model
            self.cost = 0.01 if isinstance(model, BoomModel) else 0.02
            self.n_calls = 1 if isinstance(model, BoomModel) else 2

        def run(self, task: str):
            if isinstance(self.model, BoomModel):
                raise ConnectionError("connection reset by peer")
            return {
                "exit_status": "Submitted",
                "submission": "ok after failover",
            }

    monkeypatch.setattr(agent_runner, "LitellmModel", fake_litellm)
    monkeypatch.setattr(agent_runner, "DefaultAgent", BoomAgent)
    output_dir = tmp_path / "output"

    result = agent_runner.run_agent(context, repo, output_dir)

    assert result.status == "success"
    assert created == ["primary/model", "fallback/model"]
    assert result.model_name == "fallback/model"
    assert result.attempted_models == ["primary/model", "fallback/model"]
    assert result.cost is not None
    assert result.cost.attempted_models == ["primary/model", "fallback/model"]
    assert (output_dir / "model-report.json").exists()


def test_recover_submission_from_reasoning_log(tmp_path: Path) -> None:
    log_path = tmp_path / "agent-log.json"
    review = "This is a sufficiently long review body for recovery."
    log_path.write_text(
        json.dumps(
            {
                "messages": [
                    {"role": "assistant", "content": "", "reasoning_content": "short"},
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": review,
                    },
                    {
                        "role": "exit",
                        "content": "",
                        "extra": {"exit_status": "Submitted"},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    recovered = agent_runner._recover_submission_from_log(log_path)
    assert "sufficiently long review body" in recovered


def test_environment_sanitizes_command_output(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "super-secret-value")
    python_exe = sys.executable.replace("\\", "/")
    command = (
        f"\"{python_exe}\" -c \"print('super-secret-value'); print('ghp_1234567890abcdefghij')\""
    )
    environment = SafeLocalEnvironment(cwd=str(tmp_path), timeout=10)

    result = environment.execute({"command": command})

    assert result["returncode"] == 0
    assert "super-secret-value" not in result["output"]
    assert "ghp_1234567890abcdefghij" not in result["output"]
    assert result["output"].count("[REDACTED]") == 2


def test_save_sanitized_log_redacts_nested_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "super-secret-value")
    raw_path = tmp_path / "agent-log.raw.json"
    safe_path = tmp_path / "agent-log.json"
    raw_path.write_text(
        json.dumps(
            {
                "steps": [{"output": "super-secret-value"}],
                "token": "ghp_1234567890abcdefghij",
            }
        ),
        encoding="utf-8",
    )

    agent_runner._save_sanitized_log(raw_path, safe_path)

    safe_text = safe_path.read_text(encoding="utf-8")
    assert "super-secret-value" not in safe_text
    assert "ghp_1234567890abcdefghij" not in safe_text
    assert safe_text.count("[REDACTED]") == 2
    assert not raw_path.exists()
