import base64
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Optional


def _remove_readonly(func, path, _):
    """Windows helper to delete read-only .git files cleanly."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


class GitSandboxManager:
    """Manages isolated Git workspaces, checkpoints, and time-travel rollbacks."""

    def __init__(self, repo_url: str, github_token: Optional[str] = None):
        self.repo_url = repo_url
        self.github_token = github_token
        self.workspace_dir: Optional[Path] = None
        self.checkpoints: list[str] = []

    def _run_git(self, *args: str, cwd: Optional[Path] = None) -> str:
        """Executes a git command safely and returns stdout."""
        work_dir = cwd or self.workspace_dir
        env = os.environ.copy()
        if self.github_token and self.repo_url.startswith("https://github.com/"):
            try:
                config_count = int(env.get("GIT_CONFIG_COUNT", "0"))
            except ValueError:
                config_count = 0
            header = base64.b64encode(
                f"x-access-token:{self.github_token}".encode("utf-8")
            ).decode("ascii")
            env[f"GIT_CONFIG_KEY_{config_count}"] = "http.https://github.com/.extraheader"
            env[f"GIT_CONFIG_VALUE_{config_count}"] = f"AUTHORIZATION: basic {header}"
            env["GIT_CONFIG_COUNT"] = str(config_count + 1)
        result = subprocess.run(
            ["git", *args],
            cwd=str(work_dir) if work_dir else None,
            capture_output=True,
            text=True,
            check=True,
            env=env,
        )
        return result.stdout.strip()

    def setup_workspace(self, branch_name: str = "agent-fix/auto-patch") -> Path:
        """Clones the target repo into an isolated temp folder and checks out a new branch."""
        temp_root = Path(tempfile.mkdtemp(prefix="swe_sandbox_"))
        self.workspace_dir = temp_root / "repo"

        local_repo = Path(self.repo_url).expanduser()
        if local_repo.is_dir() and (local_repo / ".git").is_dir():
            # Local clone transport starts git-upload-pack via Git for Windows' MSYS shell.
            # Copying the local Git database avoids that subprocess and keeps all changes isolated.
            self.workspace_dir.mkdir(parents=True)
            shutil.copytree(local_repo / ".git", self.workspace_dir / ".git")
            if self._has_core_worktree():
                self._run_git("config", "--unset", "core.worktree")
            disabled_hooks = self.workspace_dir / ".git" / "codex-disabled-hooks"
            disabled_hooks.mkdir(exist_ok=True)
            self._run_git("config", "core.hooksPath", str(disabled_hooks))
            self._run_git("reset", "--hard", "HEAD")
            self._run_git("clean", "-fd")
        else:
            self._run_git("clone", "--depth", "1", self.repo_url, str(self.workspace_dir), cwd=temp_root)

        # Configure local git identity inside sandbox so commits never fail
        self._run_git("config", "user.name", "Autonomous-SWE-Agent")
        self._run_git("config", "user.email", "agent@autonomous-swe.local")

        # Create and switch to isolated fix branch
        self._run_git("checkout", "-b", branch_name)

        # Record initial baseline commit hash
        base_hash = self._run_git("rev-parse", "HEAD")
        self.checkpoints.append(base_hash)
        return self.workspace_dir

    def _has_core_worktree(self) -> bool:
        """Check whether copied Git metadata has an absolute worktree override."""
        result = subprocess.run(
            ["git", "config", "--local", "--get", "core.worktree"],
            cwd=str(self.workspace_dir),
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def create_checkpoint(self, message: str = "agent checkpoint") -> str:
        """Stages and commits current workspace state as a rollback point."""
        self._run_git("add", "-A")
        status = self._run_git("status", "--porcelain")
        if not status:
            return self.checkpoints[-1]

        self._run_git("commit", "-m", message)
        commit_hash = self._run_git("rev-parse", "HEAD")
        self.checkpoints.append(commit_hash)
        return commit_hash

    def rollback_to_last_checkpoint(self) -> str:
        """Time-travels back to the previous checkpoint, discarding failed edits."""
        if len(self.checkpoints) > 1:
            self.checkpoints.pop()
        target_hash = self.checkpoints[-1]
        self._run_git("reset", "--hard", target_hash)
        self._run_git("clean", "-fd")
        return target_hash

    def get_diff(self) -> str:
        """Returns the full unified git diff from the initial baseline commit."""
        base_hash = self.checkpoints[0]
        self._run_git("add", "-A")
        return self._run_git("diff", base_hash)

    def cleanup(self):
        """Safely deletes the temporary workspace folder on Windows."""
        if self.workspace_dir and self.workspace_dir.parent.exists():
            shutil.rmtree(self.workspace_dir.parent, onerror=_remove_readonly)
