import base64
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

from sandbox.git_manager import GitSandboxManager


def test_github_token_is_passed_as_temporary_git_header_not_remote_url(tmp_path):
    manager = GitSandboxManager(
        "https://github.com/example/private-repo.git",
        github_token="secret-token-for-test",
    )
    expected_header = "AUTHORIZATION: basic " + base64.b64encode(
        b"x-access-token:secret-token-for-test"
    ).decode("ascii")

    with patch("sandbox.git_manager.subprocess.run") as run:
        run.return_value.stdout = "cloned"
        result = manager._run_git("clone", manager.repo_url, str(tmp_path))

    assert result == "cloned"
    command = run.call_args.args[0]
    env = run.call_args.kwargs["env"]
    assert manager.repo_url in command
    assert "secret-token-for-test" not in " ".join(command)
    auth_index = int(env["GIT_CONFIG_COUNT"]) - 1
    assert env[f"GIT_CONFIG_KEY_{auth_index}"] == "http.https://github.com/.extraheader"
    assert env[f"GIT_CONFIG_VALUE_{auth_index}"] == expected_header
    assert int(env["GIT_CONFIG_COUNT"]) == int(os.environ.get("GIT_CONFIG_COUNT", "0")) + 1


def test_local_repository_setup_copies_git_state_into_isolated_workspace(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=source, check=True)
    subprocess.run(["git", "config", "user.name", "Test Owner"], cwd=source, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=source, check=True)
    (source / "module.py").write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "module.py"], cwd=source, check=True)
    subprocess.run(["git", "commit", "-qm", "baseline"], cwd=source, check=True)
    source_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=source, capture_output=True, text=True, check=True
    ).stdout.strip()

    manager = GitSandboxManager(str(source))
    workspace = manager.setup_workspace("agent-fix/test")
    try:
        workspace_head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=workspace, capture_output=True, text=True, check=True
        ).stdout.strip()
        branch = subprocess.run(
            ["git", "branch", "--show-current"], cwd=workspace, capture_output=True, text=True, check=True
        ).stdout.strip()

        assert workspace_head == source_head
        assert branch == "agent-fix/test"
        assert (workspace / "module.py").read_text(encoding="utf-8") == "value = 1\n"
        disabled_hooks = subprocess.run(
            ["git", "config", "--local", "--get", "core.hooksPath"],
            cwd=workspace,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        assert Path(disabled_hooks).resolve() == (workspace / ".git" / "codex-disabled-hooks").resolve()
        assert not subprocess.run(
            ["git", "status", "--porcelain"], cwd=source, capture_output=True, text=True, check=True
        ).stdout.strip()
    finally:
        manager.cleanup()
